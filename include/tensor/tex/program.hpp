// tensor::tex::program — runtime support for documents run as programs.
//
// `lyx_to_tex.py --program` turns a LyX document into a C++ program: the
// document's conditions (data files, initial values, iteration counts) become
// calls into this header, and its equations become `_tex` literals that the
// compiler checks. This header only does the I/O around them:
//
//   load_csv  — read a tensor from a CSV file, recording each axis extent;
//   fill      — make a tensor of one value, taking extents from the record;
//   report    — print a scalar, or write a tensor to CSV and print its shape.
//
// Axis extents are recorded by label: the first file that uses a label fixes
// its extent, and any later use with a different extent is an error that
// names the document line (`where`).
#pragma once

#include <tensor/core/typed_tensor.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace tensor::tex::program {

template <class>
struct value_type_of;
template <class T, core::FixedString... L>
struct value_type_of<core::TypedTensor<T, L...>> {
    using type = T;
};
template <class X>
using T_of_t = typename value_type_of<X>::type;

// Extent of each axis label, fixed by the first file that uses the label.
class Extents {
public:
    void record(std::string_view label, std::size_t n, std::string_view where) {
        auto it = m_.find(label);
        if (it == m_.end()) {
            m_.emplace(std::string(label), n);
        } else if (it->second != n) {
            throw std::runtime_error(std::string(where) + ": axis '" + std::string(label) + "' has extent " +
                                     std::to_string(n) + ", but an earlier tensor gave it " +
                                     std::to_string(it->second));
        }
    }
    [[nodiscard]] std::size_t at(std::string_view label, std::string_view where) const {
        auto it = m_.find(label);
        if (it == m_.end()) {
            throw std::runtime_error(std::string(where) + ": the extent of axis '" + std::string(label) +
                                     "' is unknown (no data file uses it yet)");
        }
        return it->second;
    }

private:
    std::map<std::string, std::size_t, std::less<>> m_;
};

namespace detail {

inline std::vector<std::vector<double>> read_rows(std::string const& path, std::string_view where,
                                                 std::vector<std::size_t>* shape = nullptr) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error(std::string(where) + ": cannot open '" + path + "'");
    std::vector<std::vector<double>> rows;
    std::string line;
    while (std::getline(in, line)) {
        if (line.rfind("# shape:", 0) == 0 && shape) {
            std::stringstream ss(line.substr(8));
            std::string cell;
            while (std::getline(ss, cell, ',')) shape->push_back(std::stoul(cell));
            continue;
        }
        if (line.empty() || line[0] == '#') continue;
        std::vector<double> row;
        std::stringstream ss(line);
        std::string cell;
        while (std::getline(ss, cell, ',')) {
            try {
                row.push_back(std::stod(cell));
            } catch (std::exception const&) {
                throw std::runtime_error(std::string(where) + ": '" + path + "' line " +
                                         std::to_string(rows.size() + 1) + ": not a number: '" + cell + "'");
            }
        }
        if (!rows.empty() && row.size() != rows.front().size()) {
            throw std::runtime_error(std::string(where) + ": '" + path + "' has rows of different lengths");
        }
        rows.push_back(std::move(row));
    }
    if (rows.empty()) throw std::runtime_error(std::string(where) + ": '" + path + "' has no data");
    return rows;
}

}  // namespace detail

// Read a tensor from a CSV file. Rank 2: rows are the first label, columns
// the second. Rank 1: one column or one row. Rank 0: one value. Higher rank:
// a "# shape: a,b,c" line, then the values in row-major order.
template <class T, core::FixedString... L>
[[nodiscard]] core::TypedTensor<T, L...> load_csv(Extents& ext, std::string const& path, std::string_view where) {
    constexpr std::size_t R = sizeof...(L);
    std::vector<std::size_t> shape;
    auto rows = detail::read_rows(path, where, &shape);
    std::vector<T> values;
    for (auto const& r : rows)
        for (double v : r) values.push_back(static_cast<T>(v));
    std::array<std::size_t, R> extents{};
    if constexpr (R > 2) {
        if (shape.size() != R) {
            throw std::runtime_error(std::string(where) + ": '" + path + "' needs a '# shape:' line with " +
                                     std::to_string(R) + " extents");
        }
        std::size_t total = 1;
        for (std::size_t i = 0; i < R; ++i) total *= (extents[i] = shape[i]);
        if (total != values.size()) {
            throw std::runtime_error(std::string(where) + ": '" + path + "' holds " + std::to_string(values.size()) +
                                     " values, but its shape needs " + std::to_string(total));
        }
    } else if constexpr (R == 2) {
        extents = {rows.size(), rows.front().size()};
    } else if constexpr (R == 1) {
        extents = {values.size()};
        if (rows.size() != 1 && rows.front().size() != 1) {
            throw std::runtime_error(std::string(where) + ": '" + path + "' is a table, but the tensor has one axis");
        }
    } else if (values.size() != 1) {
        throw std::runtime_error(std::string(where) + ": '" + path + "' must hold one value for a scalar");
    }
    std::array<std::string_view, R> labels{L.view()...};
    for (std::size_t i = 0; i < R; ++i) ext.record(labels[i], extents[i], where);
    return core::TypedTensor<T, L...>(extents, std::move(values));
}

// A tensor whose every element is `value`, with extents taken from the record.
template <class T, core::FixedString... L>
[[nodiscard]] core::TypedTensor<T, L...> fill(Extents const& ext, T value, std::string_view where) {
    constexpr std::size_t R = sizeof...(L);
    std::array<std::string_view, R> labels{L.view()...};
    std::array<std::size_t, R> extents{};
    std::size_t total = 1;
    for (std::size_t i = 0; i < R; ++i) {
        extents[i] = ext.at(labels[i], where);
        total *= extents[i];
    }
    return core::TypedTensor<T, L...>(extents, std::vector<T>(total, value));
}

namespace detail {

// Position of `label` among the labels of a dynamic tensor, or throw.
template <class T>
std::size_t axis_of(core::DynamicTensor<T> const& d, std::string_view label) {
    auto const& axes = d.shape().axes();
    for (std::size_t i = 0; i < axes.size(); ++i) {
        if (axes[i].label == label) return i;
    }
    throw std::logic_error("tex::program: no axis '" + std::string(label) + "'");
}

// Row-major strides of a dynamic tensor.
template <class T>
std::vector<std::size_t> strides_of(core::DynamicTensor<T> const& d) {
    auto const& axes = d.shape().axes();
    std::vector<std::size_t> s(axes.size(), 1);
    for (std::size_t k = axes.size(); k-- > 1;) s[k - 1] = s[k] * axes[k].extent;
    return s;
}

}  // namespace detail

// The slice of `src` at position `at` (0-based) along `label`: a tensor with
// that axis removed. `Out...` are the remaining labels in their order in src.
// Used for an index fixed by an iteration ("for s = 1, ..., S").
template <class T, core::FixedString... Out, class Src>
[[nodiscard]] core::TypedTensor<T, Out...> slice(Src const& src, std::string_view label, std::size_t at,
                                                 std::string_view where) {
    auto d = src.to_dynamic();
    std::size_t ax = detail::axis_of(d, label);
    auto const& axes = d.shape().axes();
    if (at >= axes[ax].extent) {
        throw std::runtime_error(std::string(where) + ": index " + std::string(label) + " = " +
                                 std::to_string(at + 1) + " is past its extent " + std::to_string(axes[ax].extent));
    }
    auto st = detail::strides_of(d);
    std::array<std::size_t, sizeof...(Out)> extents{};
    std::size_t total = 1;
    for (std::size_t i = 0, o = 0; i < axes.size(); ++i) {
        if (i == ax) continue;
        total *= (extents[o++] = axes[i].extent);
    }
    std::vector<T> values;
    values.reserve(total);
    for (std::size_t flat = 0; flat < d.size(); ++flat) {
        if ((flat / st[ax]) % axes[ax].extent == at) values.push_back(d[flat]);
    }
    return core::TypedTensor<T, Out...>(extents, std::move(values));
}

// Write `value` into the slice of `dst` at position `at` along `label`.
template <class Dst, class Val>
void assign_slice(Dst& dst, std::string_view label, std::size_t at, Val const& value, std::string_view where) {
    auto d = dst.to_dynamic();
    std::size_t ax = detail::axis_of(d, label);
    auto const& axes = d.shape().axes();
    if (at >= axes[ax].extent) {
        throw std::runtime_error(std::string(where) + ": index " + std::string(label) + " = " +
                                 std::to_string(at + 1) + " is past its extent " + std::to_string(axes[ax].extent));
    }
    // Lay the value out in dst's label order (without the sliced axis).
    std::vector<std::string> order;
    for (std::size_t i = 0; i < axes.size(); ++i) {
        if (i != ax) order.push_back(axes[i].label);
    }
    auto v = value.to_dynamic();
    auto vst = detail::strides_of(v);
    std::vector<std::size_t> vpos(order.size());
    for (std::size_t i = 0; i < order.size(); ++i) vpos[i] = detail::axis_of(v, order[i]);
    auto st = detail::strides_of(d);
    std::vector<T_of_t<Dst>> out(d.data(), d.data() + d.size());
    std::size_t vi_count = v.size();
    (void)vi_count;
    for (std::size_t flat = 0; flat < d.size(); ++flat) {
        if ((flat / st[ax]) % axes[ax].extent != at) continue;
        std::size_t src = 0;
        for (std::size_t i = 0, o = 0; i < axes.size(); ++i) {
            if (i == ax) continue;
            std::size_t idx = (flat / st[i]) % axes[i].extent;
            src += idx * vst[vpos[o++]];
        }
        out[flat] = v[src];
    }
    dst = Dst::from_dynamic(core::DynamicTensor<T_of_t<Dst>>(d.shape(), std::move(out)));
}

// Appends a tensor to a CSV file each time it is written: one line of
// row-major values per write, after a header naming the labels and extents.
class Recorder {
public:
    template <class T, core::FixedString... L>
    void write(std::string const& path, core::TypedTensor<T, L...> const& t, std::string_view where) {
        auto d = t.to_dynamic();
        bool first = opened_.insert(path).second;
        std::ofstream out(path, first ? std::ios::trunc : std::ios::app);
        if (!out) throw std::runtime_error(std::string(where) + ": cannot write '" + path + "'");
        if (first) {
            out << "# shape:";
            auto const& axes = d.shape().axes();
            for (std::size_t i = 0; i < axes.size(); ++i) out << (i ? "," : " ") << axes[i].extent;
            out << "  labels:";
            for (std::size_t i = 0; i < axes.size(); ++i) out << (i ? "," : " ") << axes[i].label;
            out << "\n";
        }
        out.precision(10);
        for (std::size_t i = 0; i < d.size(); ++i) out << (i ? "," : "") << static_cast<double>(d[i]);
        out << "\n";
    }

private:
    std::set<std::string> opened_;
};

// Print a scalar as `name = value`; write any other tensor to
// `<dir>/<name>.csv` (rank ≤ 2) and print its shape.
template <class T, core::FixedString... L>
void report(std::string_view name, core::TypedTensor<T, L...> const& t, std::string const& dir) {
    auto d = t.to_dynamic();
    constexpr std::size_t R = sizeof...(L);
    if constexpr (R == 0) {
        std::printf("%.*s = %.6g\n", static_cast<int>(name.size()), name.data(), static_cast<double>(d[0]));
    } else {
        std::array<std::string_view, R> labels{L.view()...};
        std::string shape;
        std::size_t total = 1;
        for (std::size_t i = 0; i < R; ++i) {
            std::size_t n = d.shape().axes()[i].extent;
            total *= n;
            if (i) shape += ", ";
            shape += labels[i];
            shape += "=";
            shape += std::to_string(n);
        }
        std::string file = dir + "/" + std::string(name) + ".csv";
        if constexpr (R <= 2) {
            std::ofstream out(file);
            std::size_t cols = R == 2 ? d.shape().axes()[1].extent : total;
            for (std::size_t i = 0; i < total; ++i) {
                out << static_cast<double>(d[i]) << ((i + 1) % cols == 0 ? "\n" : ",");
            }
        } else {
            file = "(rank > 2: not written)";
        }
        std::printf("%.*s[%s] -> %s\n", static_cast<int>(name.size()), name.data(), shape.c_str(), file.c_str());
    }
}

}  // namespace tensor::tex::program
