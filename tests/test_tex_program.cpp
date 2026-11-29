// Tests for tensor::tex::program — the I/O around a document run as a program
// (lyx_to_tex.py --program). The end-to-end run of a LyX document is in the
// LyX export CI; these cover the header on every compiler.

#include <doctest/doctest.h>

#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>

#include "tensor/tex/program.hpp"
#include "tensor/tex/static.hpp"

namespace tp = tensor::tex::program;
using tensor::tex::ct::bind;
using namespace tensor::tex::ct::literals;

namespace {
std::string write_temp(std::string const& name, std::string const& text) {
    auto path = std::filesystem::temp_directory_path() / ("tensor_tex_program_" + name);
    std::ofstream(path) << text;
    return path.string();
}
}  // namespace

TEST_CASE("program: load_csv records extents and fill reuses them") {
    tp::Extents ext;
    auto x = tp::load_csv<double, "n", "f">(ext, write_temp("x.csv", "# comment\n1,2\n3,4\n5,6\n"), "doc.lyx:1");
    auto d = x.to_dynamic();
    CHECK(d.shape().axes()[0].extent == 3);
    CHECK(d.shape().axes()[1].extent == 2);
    CHECK(d[5] == doctest::Approx(6.0));

    auto w = tp::fill<double, "f">(ext, 0.5, "doc.lyx:2");
    CHECK(w.to_dynamic().shape().axes()[0].extent == 2);

    // The loaded and filled tensors feed a checked equation.
    auto y = R"(y_{n}=\sum_{f}x_{n,f}w_{f})"_tex(bind<"x">(x), bind<"w">(w));
    auto yd = y.to_dynamic();
    CHECK(yd[0] == doctest::Approx(1.5));
    CHECK(yd[2] == doctest::Approx(5.5));
}

TEST_CASE("program: a scalar and a vector from CSV") {
    tp::Extents ext;
    auto s = tp::load_csv<double>(ext, write_temp("s.csv", "150\n"), "doc.lyx:1");
    CHECK(s.to_dynamic()[0] == doctest::Approx(150.0));
    auto v = tp::load_csv<double, "c">(ext, write_temp("v.csv", "1\n2\n3\n"), "doc.lyx:2");
    CHECK(v.to_dynamic().shape().axes()[0].extent == 3);
}

TEST_CASE("program: errors name the document line") {
    tp::Extents ext;
    (void)tp::load_csv<double, "n", "f">(ext, write_temp("a.csv", "1,2\n3,4\n"), "doc.lyx:7");
    CHECK_THROWS_WITH_AS((tp::load_csv<double, "n", "c">(ext, write_temp("b.csv", "1\n2\n3\n"), "doc.lyx:9")),
                         doctest::Contains("doc.lyx:9: axis 'n' has extent 3"), std::runtime_error);
    CHECK_THROWS_WITH_AS((tp::fill<double, "k">(ext, 0.0, "doc.lyx:11")),
                         doctest::Contains("doc.lyx:11: the extent of axis 'k' is unknown"), std::runtime_error);
    CHECK_THROWS_WITH_AS((tp::load_csv<double, "n">(ext, "/nonexistent/file.csv", "doc.lyx:12")),
                         doctest::Contains("doc.lyx:12: cannot open"), std::runtime_error);
    CHECK_THROWS_AS((tp::load_csv<double, "n", "f">(ext, write_temp("r.csv", "1,2\n3\n"), "doc.lyx:13")),
                    std::runtime_error);
}

TEST_CASE("program: report writes a tensor to CSV") {
    tp::Extents ext;
    auto x = tp::load_csv<double, "n", "f">(ext, write_temp("w.csv", "1,2\n3,4\n"), "doc.lyx:1");
    auto dir = (std::filesystem::temp_directory_path() / "tensor_tex_program_out").string();
    std::filesystem::create_directories(dir);
    tp::report("x", x, dir);
    std::ifstream in(dir + "/x.csv");
    std::string all((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    CHECK(all == "1,2\n3,4\n");
}

TEST_CASE("program: slice and assign_slice follow the named axis") {
    tp::Extents ext;
    auto a = tp::load_csv<double, "s", "m">(ext, write_temp("a.csv", "1,2,3\n4,5,6\n"), "doc.lyx:1");
    auto row = tp::slice<double, "m">(a, "s", 1, "doc.lyx:2");
    auto rd = row.to_dynamic();
    CHECK(rd[0] == doctest::Approx(4.0));
    CHECK(rd[2] == doctest::Approx(6.0));
    auto col = tp::slice<double, "s">(a, "m", 2, "doc.lyx:3");
    CHECK(col.to_dynamic()[1] == doctest::Approx(6.0));
    CHECK_THROWS_WITH_AS((tp::slice<double, "m">(a, "s", 2, "doc.lyx:4")),
                         doctest::Contains("doc.lyx:4: index s = 3 is past its extent 2"), std::runtime_error);

    tensor::core::TypedTensor<double, "m"> v({3}, {7, 8, 9});
    tp::assign_slice(a, "s", 0, v, "doc.lyx:5");
    auto ad = a.to_dynamic();
    CHECK(ad[0] == doctest::Approx(7.0));
    CHECK(ad[2] == doctest::Approx(9.0));
    CHECK(ad[3] == doctest::Approx(4.0));  // the other slice is untouched
}

TEST_CASE("program: a rank-3 CSV needs its shape line") {
    tp::Extents ext;
    auto e = tp::load_csv<double, "i", "j", "l">(ext, write_temp("e.csv", "# shape: 2,1,2\n1\n2\n3\n4\n"), "doc.lyx:1");
    CHECK(e.to_dynamic()[3] == doctest::Approx(4.0));
    CHECK_THROWS_WITH_AS((tp::load_csv<double, "p", "q", "r">(ext, write_temp("f.csv", "1\n2\n"), "doc.lyx:2")),
                         doctest::Contains("needs a '# shape:' line"), std::runtime_error);
}

TEST_CASE("program: Recorder appends one line per write") {
    auto path = (std::filesystem::temp_directory_path() / "tensor_tex_program_rec.csv").string();
    tp::Recorder rec;
    tensor::core::TypedTensor<double, "l"> x({2}, {1, 2});
    rec.write(path, x, "doc.lyx:1");
    rec.write(path, x, "doc.lyx:1");
    std::ifstream in(path);
    std::string all((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    CHECK(all == "# shape: 2  labels: l\n1,2\n1,2\n");
}
