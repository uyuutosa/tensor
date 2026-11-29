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
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace tensor::tex::program {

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

inline std::vector<std::vector<double>> read_rows(std::string const& path, std::string_view where) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error(std::string(where) + ": cannot open '" + path + "'");
    std::vector<std::vector<double>> rows;
    std::string line;
    while (std::getline(in, line)) {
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

// Read a tensor of rank 0, 1 or 2 from a CSV file. Rank 2: rows are the first
// label, columns the second. Rank 1: one column or one row. Rank 0: one value.
template <class T, core::FixedString... L>
[[nodiscard]] core::TypedTensor<T, L...> load_csv(Extents& ext, std::string const& path, std::string_view where) {
    constexpr std::size_t R = sizeof...(L);
    static_assert(R <= 2, "load_csv: a CSV file holds a tensor of rank 0, 1 or 2");
    auto rows = detail::read_rows(path, where);
    std::vector<T> values;
    for (auto const& r : rows)
        for (double v : r) values.push_back(static_cast<T>(v));
    std::array<std::size_t, R> extents{};
    if constexpr (R == 2) {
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
