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
