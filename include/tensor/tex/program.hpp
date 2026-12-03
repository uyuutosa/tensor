// tensor::tex::program — runtime support for documents run as programs.
//
// `lyx_to_tex.py --program` turns a LyX document into a C++ program: the
// document's conditions (data files, initial values, iteration counts) become
// calls into this header, and its equations become `_tex` literals that the
// compiler checks. This header only does the I/O around them:
//
//   load_csv  — read a tensor from a CSV file, recording each axis extent;
//   fill      — make a tensor of one value, taking extents from the record;
//   report    — print a scalar, or write a tensor to CSV and print its shape;
//   relabel   — the same values under other axis labels (by position);
//   eye       — the Kronecker delta of two labels (an identity matrix);
//   Split     — run the steps once per part of an independent index, in threads.
//
// Axis extents are recorded by label: the first file that uses a label fixes
// its extent, and any later use with a different extent is an error that
// names the document line (`where`).
#pragma once

#include <tensor/core/typed_tensor.hpp>

#include <algorithm>
#include <array>
#include <cstdlib>
#include <exception>
#include <cstddef>
#include <cstdio>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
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
// An index has one extent at both heights: the upper label "^a" and the lower
// label "a" share it.
class Extents {
public:
    void record(std::string_view label, std::size_t n, std::string_view where) {
        auto it = m_.find(key(label));
        if (it == m_.end()) {
            m_.emplace(std::string(key(label)), n);
        } else if (it->second != n) {
            throw std::runtime_error(std::string(where) + ": axis '" + std::string(label) + "' has extent " +
                                     std::to_string(n) + ", but an earlier tensor gave it " +
                                     std::to_string(it->second));
        }
    }
    [[nodiscard]] std::size_t at(std::string_view label, std::string_view where) const {
        auto it = m_.find(key(label));
        if (it == m_.end()) {
            throw std::runtime_error(std::string(where) + ": the extent of axis '" + std::string(label) +
                                     "' is unknown (no data file uses it yet)");
        }
        return it->second;
    }

    [[nodiscard]] bool has(std::string_view label) const { return m_.find(key(label)) != m_.end(); }

    // A copy with the extent of one label replaced (a part of an independent index).
    [[nodiscard]] Extents with(std::string_view label, std::size_t n) const {
        Extents e = *this;
        e.m_[std::string(key(label))] = n;
        return e;
    }

private:
    [[nodiscard]] static std::string_view key(std::string_view label) {
        return !label.empty() && label.front() == '^' ? label.substr(1) : label;
    }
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

// The Kronecker delta of two labels: 1 where the two indices are equal, 0
// elsewhere (a paper writing \delta_{p,k} without loading it). The two labels
// must have one extent; if only one of them has an extent yet, the other gets it.
template <class T, core::FixedString A, core::FixedString B>
[[nodiscard]] core::TypedTensor<T, A, B> eye(Extents& ext, std::string_view where) {
    std::string_view a = A.view(), b = B.view();
    if (!ext.has(a) && !ext.has(b)) {
        throw std::runtime_error(std::string(where) + ": the extents of '" + std::string(a) + "' and '" +
                                 std::string(b) + "' are unknown, so \\delta_{" + std::string(a) + "," +
                                 std::string(b) + "} has no size (no data file uses either yet)");
    }
    std::size_t const n = ext.has(a) ? ext.at(a, where) : ext.at(b, where);
    ext.record(a, n, where);
    ext.record(b, n, where);
    std::vector<T> values(n * n, T(0));
    for (std::size_t i = 0; i < n; ++i) values[i * n + i] = T(1);
    return core::TypedTensor<T, A, B>(std::array<std::size_t, 2>{n, n}, std::move(values));
}

// The same values with the axes renamed by position: the k-th label of `src`
// becomes the k-th of `To...` (a paper writing R_{p} for data declared R_{r}).
// The new labels' extents are recorded, so data along them must agree.
template <class T, core::FixedString... To, class Src>
[[nodiscard]] core::TypedTensor<T, To...> relabel(Extents& ext, Src const& src, std::string_view where) {
    auto d = src.to_dynamic();
    auto const& axes = d.shape().axes();
    constexpr std::size_t R = sizeof...(To);
    if (axes.size() != R) {
        throw std::logic_error(std::string(where) + ": relabel changes the number of axes");
    }
    std::array<std::string_view, R> labels{To.view()...};
    std::array<std::size_t, R> extents{};
    for (std::size_t i = 0; i < R; ++i) {
        extents[i] = axes[i].extent;
        ext.record(labels[i], extents[i], where);
    }
    std::vector<T> values(d.data(), d.data() + d.size());
    return core::TypedTensor<T, To...>(extents, std::move(values));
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

namespace detail {

// A tensor as plain data: axes (label, extent) and row-major values.
struct Flat {
    std::vector<core::Axis> axes;
    std::vector<double> values;
};

template <class T, core::FixedString... L>
Flat flat_of(core::TypedTensor<T, L...> const& t) {
    auto d = t.to_dynamic();
    Flat f;
    f.axes.assign(d.shape().axes().begin(), d.shape().axes().end());
    f.values.reserve(d.size());
    for (std::size_t i = 0; i < d.size(); ++i) f.values.push_back(static_cast<double>(d[i]));
    return f;
}

inline void append_line(std::string const& path, Flat const& f, bool first, std::string_view where) {
    std::ofstream out(path, first ? std::ios::trunc : std::ios::app);
    if (!out) throw std::runtime_error(std::string(where) + ": cannot write '" + path + "'");
    if (first) {
        out << "# shape:";
        for (std::size_t i = 0; i < f.axes.size(); ++i) out << (i ? "," : " ") << f.axes[i].extent;
        out << "  labels:";
        for (std::size_t i = 0; i < f.axes.size(); ++i) out << (i ? "," : " ") << f.axes[i].label;
        out << "\n";
    }
    out.precision(10);
    for (std::size_t i = 0; i < f.values.size(); ++i) out << (i ? "," : "") << f.values[i];
    out << "\n";
}

// Join the parts of a tensor along `label`, in part order. A tensor without
// that axis is the same in every part (the generator checks it); part 0 is kept.
inline Flat join(std::vector<Flat const*> const& parts, std::string_view label) {
    Flat const& p0 = *parts.front();
    std::size_t ax = p0.axes.size();
    for (std::size_t i = 0; i < p0.axes.size(); ++i) {
        if (p0.axes[i].label == label) ax = i;
    }
    if (ax == p0.axes.size() || parts.size() == 1) return p0;
    std::size_t outer = 1, inner = 1;
    for (std::size_t i = 0; i < ax; ++i) outer *= p0.axes[i].extent;
    for (std::size_t i = ax + 1; i < p0.axes.size(); ++i) inner *= p0.axes[i].extent;
    Flat r;
    r.axes = p0.axes;
    r.axes[ax].extent = 0;
    for (auto const* p : parts) r.axes[ax].extent += p->axes[ax].extent;
    r.values.reserve(outer * r.axes[ax].extent * inner);
    for (std::size_t o = 0; o < outer; ++o) {
        for (auto const* p : parts) {
            std::size_t len = p->axes[ax].extent * inner;
            auto it = p->values.begin() + static_cast<std::ptrdiff_t>(o * len);
            r.values.insert(r.values.end(), it, it + static_cast<std::ptrdiff_t>(len));
        }
    }
    return r;
}

}  // namespace detail

// Appends a tensor to a CSV file each time it is written: one line of
// row-major values per write, after a header naming the labels and extents.
// A recorder of a part (see Split) keeps the lines in memory instead.
class Recorder {
public:
    Recorder() = default;
    explicit Recorder(bool in_memory) : memory_(in_memory) {}

    template <class T, core::FixedString... L>
    void write(std::string const& path, core::TypedTensor<T, L...> const& t, std::string_view where) {
        auto f = detail::flat_of(t);
        if (memory_) {
            auto it = std::find_if(kept_.begin(), kept_.end(), [&](auto const& k) { return k.first == path; });
            if (it == kept_.end()) {
                kept_.emplace_back(path, std::vector<detail::Flat>{});
                it = std::prev(kept_.end());
            }
            it->second.push_back(std::move(f));
            return;
        }
        detail::append_line(path, f, opened_.insert(path).second, where);
    }

    // Lines kept in memory, per file, in the order the files were first written.
    [[nodiscard]] std::vector<std::pair<std::string, std::vector<detail::Flat>>> const& kept() const { return kept_; }

private:
    bool memory_ = false;
    std::set<std::string> opened_;
    std::vector<std::pair<std::string, std::vector<detail::Flat>>> kept_;
};

// Print a scalar as `name = value`; write any other tensor to
// `<dir>/<name>.csv` (rank <= 2) and print its shape.
inline void report_flat(std::string_view name, detail::Flat const& f, std::string const& dir) {
    std::size_t const R = f.axes.size();
    if (R == 0) {
        std::printf("%.*s = %.6g\n", static_cast<int>(name.size()), name.data(), f.values[0]);
        return;
    }
    std::string shape;
    for (std::size_t i = 0; i < R; ++i) {
        if (i) shape += ", ";
        shape += f.axes[i].label + "=" + std::to_string(f.axes[i].extent);
    }
    std::string file = dir + "/" + std::string(name) + ".csv";
    if (R <= 2) {
        std::ofstream out(file);
        std::size_t cols = R == 2 ? f.axes[1].extent : f.values.size();
        for (std::size_t i = 0; i < f.values.size(); ++i) {
            out << f.values[i] << ((i + 1) % cols == 0 ? "\n" : ",");
        }
    } else {
        file = "(rank > 2: not written)";
    }
    std::printf("%.*s[%s] -> %s\n", static_cast<int>(name.size()), name.data(), shape.c_str(), file.c_str());
}

template <class T, core::FixedString... L>
void report(std::string_view name, core::TypedTensor<T, L...> const& t, std::string const& dir) {
    report_flat(name, detail::flat_of(t), dir);
}

// One part of an index declared independent ("\forall n"): rows [lo, hi) of
// that index. The document's steps run on each part with its own extents,
// recorder and results; Split joins them back in order.
class Part {
public:
    Part(std::string label, std::size_t lo, std::size_t hi, std::size_t index, Extents const& all)
        : ext(all.with(label, hi - lo)), rec(true), label_(std::move(label)), lo_(lo), hi_(hi), index_(index) {}

    Extents ext;
    Recorder rec;

    [[nodiscard]] bool first() const { return index_ == 0; }

    // This part's rows of a tensor that has the independent axis; any other
    // tensor is used whole.
    template <class T, core::FixedString... L>
    [[nodiscard]] core::TypedTensor<T, L...> take(core::TypedTensor<T, L...> const& t) const {
        constexpr std::size_t R = sizeof...(L);
        std::array<std::string_view, R> labels{L.view()...};
        std::size_t ax = R;
        for (std::size_t i = 0; i < R; ++i) {
            if (labels[i] == label_) ax = i;
        }
        if (ax == R) return t;
        auto d = t.to_dynamic();
        auto const& axes = d.shape().axes();
        std::array<std::size_t, R> extents{};
        std::size_t outer = 1, inner = 1;
        for (std::size_t i = 0; i < R; ++i) {
            extents[i] = axes[i].extent;
            if (i < ax) outer *= extents[i];
            if (i > ax) inner *= extents[i];
        }
        std::size_t const n = extents[ax];
        extents[ax] = hi_ - lo_;
        std::vector<T> values;
        values.reserve(outer * extents[ax] * inner);
        for (std::size_t o = 0; o < outer; ++o) {
            for (std::size_t k = lo_; k < hi_; ++k) {
                for (std::size_t q = 0; q < inner; ++q) values.push_back(d[(o * n + k) * inner + q]);
            }
        }
        return core::TypedTensor<T, L...>(extents, std::move(values));
    }

    // Keep a result of this part for the joined report.
    template <class T, core::FixedString... L>
    void keep(std::string const& name, core::TypedTensor<T, L...> const& t) {
        kept_.emplace_back(name, detail::flat_of(t));
    }
    [[nodiscard]] std::vector<std::pair<std::string, detail::Flat>> const& kept() const { return kept_; }

private:
    std::string label_;
    std::size_t lo_, hi_, index_;
    std::vector<std::pair<std::string, detail::Flat>> kept_;
};

// Number of parts: TENSOR_THREADS if set, else the hardware threads.
inline std::size_t part_count() {
#ifdef _MSC_VER
    // MSVC deprecates std::getenv (C4996); _dupenv_s is its replacement.
    char* e = nullptr;
    std::size_t len = 0;
    if (_dupenv_s(&e, &len, "TENSOR_THREADS") == 0 && e != nullptr) {
        long v = std::strtol(e, nullptr, 10);
        std::free(e);
        if (v > 0) return static_cast<std::size_t>(v);
    }
#else
    if (char const* e = std::getenv("TENSOR_THREADS")) {
        long v = std::strtol(e, nullptr, 10);
        if (v > 0) return static_cast<std::size_t>(v);
    }
#endif
    unsigned h = std::thread::hardware_concurrency();
    return h ? h : 1;
}

// Run the steps of a document once per part of an independent index, each
// part on its own thread, then write the joined records and results. Each
// part's arithmetic is the same as in one run over all rows, so the joined
// output equals the serial output bit for bit.
class Split {
public:
    Split(Extents const& ext, std::string label, std::string_view where) : label_(std::move(label)) {
        std::size_t const n = ext.at(label_, where);
        std::size_t const k = std::max<std::size_t>(1, std::min(part_count(), n));
        for (std::size_t i = 0; i < k; ++i) parts_.emplace_back(label_, n * i / k, n * (i + 1) / k, i, ext);
    }

    template <class F>
    void run(F&& steps) {
        std::vector<std::exception_ptr> errors(parts_.size());
        std::vector<std::thread> threads;
        threads.reserve(parts_.size());
        for (std::size_t i = 0; i < parts_.size(); ++i) {
            threads.emplace_back([&, i] {
                try {
                    steps(parts_[i]);
                } catch (...) {
                    errors[i] = std::current_exception();
                }
            });
        }
        for (auto& t : threads) t.join();
        for (auto const& e : errors) {
            if (e) std::rethrow_exception(e);
        }
    }

    // Write each recorded file and each result, joined along the index.
    void finish(std::string const& dir) const {
        auto const& files = parts_.front().rec.kept();
        for (std::size_t f = 0; f < files.size(); ++f) {
            for (std::size_t line = 0; line < files[f].second.size(); ++line) {
                std::vector<detail::Flat const*> ps;
                for (auto const& p : parts_) ps.push_back(&p.rec.kept()[f].second[line]);
                detail::append_line(files[f].first, detail::join(ps, label_), line == 0, files[f].first);
            }
        }
        auto const& results = parts_.front().kept();
        for (std::size_t r = 0; r < results.size(); ++r) {
            std::vector<detail::Flat const*> ps;
            for (auto const& p : parts_) ps.push_back(&p.kept()[r].second);
            report_flat(results[r].first, detail::join(ps, label_), dir);
        }
        std::printf("parts: %zu (independent %s)\n", parts_.size(), label_.c_str());
    }

private:
    std::string label_;
    std::vector<Part> parts_;
};

}  // namespace tensor::tex::program
