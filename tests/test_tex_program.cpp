// Tests for tensor::tex::program — the I/O around a document run as a program
// (lyx_to_tex.py --program). The end-to-end run of a LyX document is in the
// LyX export CI; these cover the header on every compiler.

#include <doctest/doctest.h>

#include <cstdlib>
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
void set_threads(char const* v) {
#ifdef _WIN32
    _putenv_s("TENSOR_THREADS", v ? v : "");
#else
    if (v) {
        ::setenv("TENSOR_THREADS", v, 1);
    } else {
        ::unsetenv("TENSOR_THREADS");
    }
#endif
}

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

TEST_CASE("program: Split runs parts of an independent index and joins them in order") {
    tp::Extents ext;
    // x_{l,n}: the independent axis n is second, so a part takes columns.
    auto x = tp::load_csv<double, "l", "n">(ext, write_temp("split.csv", "1,2,3,4,5\n10,20,30,40,50\n"), "doc.lyx:1");
    auto w = tp::load_csv<double, "l">(ext, write_temp("split_w.csv", "1\n2\n"), "doc.lyx:2");
    std::string const rec = write_temp("split_rec.csv", "");
    std::string const dir = (std::filesystem::temp_directory_path() / "tensor_tex_program_split").string();
    std::filesystem::create_directories(dir);
    for (char const* threads : {"1", "3"}) {
        set_threads(threads);
        tp::Split split(ext, "n", "doc.lyx:3");
        split.run([&](tp::Part& part) {
            auto xp = part.take(x);
            auto wp = part.take(w);  // no axis n: used whole (no CHECK here: doctest is not thread-safe)
            auto y = R"(y_{n}=\sum_{l}w_{l}x_{l,n})"_tex(bind<"x">(xp), bind<"w">(wp));
            part.rec.write(rec, y, "doc.lyx:4");
            part.rec.write(rec, xp, "doc.lyx:5");
            part.keep("y", y);
        });
        split.finish(dir);
        std::ifstream in(dir + "/y.csv");
        std::string line;
        std::getline(in, line);
        CHECK(line == "21,42,63,84,105");
        std::ifstream r(rec);
        std::string head, y_line, x_line;
        std::getline(r, head);
        std::getline(r, y_line);
        std::getline(r, x_line);
        CHECK(head == "# shape: 5  labels: n");
        CHECK(y_line == "21,42,63,84,105");
        CHECK(x_line == "1,2,3,4,5,10,20,30,40,50");
    }
    set_threads(nullptr);
}

TEST_CASE("program: an error in one part stops the Split") {
    tp::Extents ext;
    ext.record("n", 4, "doc.lyx:1");
    set_threads("2");
    tp::Split split(ext, "n", "doc.lyx:1");
    set_threads(nullptr);
    CHECK_THROWS_AS(split.run([](tp::Part& part) {
        if (!part.first()) throw std::runtime_error("doc.lyx:9: failed");
    }),
                    std::runtime_error);
}

TEST_CASE("program: relabel renames axes by position and records their extents") {
    tp::Extents ext;
    auto m = tp::load_csv<double, "e", "c">(ext, write_temp("relabel.csv", "1,2,3\n4,5,6\n"), "doc.lyx:1");
    auto r = tp::relabel<double, "e", "d">(ext, m, "doc.lyx:2");
    CHECK(ext.at("d", "doc.lyx:3") == 3);
    // N_{c,d} = sum_e M_{e,c} M_{e,d}: the Gram matrix, written with one tensor.
    auto n = R"(N_{c,d}=\sum_{e}M_{e,c}\mathrm{Md}_{e,d})"_tex(bind<"M">(m), bind<"Md">(r));
    auto nd = n.to_dynamic();
    CHECK(nd[0] == doctest::Approx(17.0));  // 1*1 + 4*4
    CHECK(nd[1] == doctest::Approx(22.0));  // 1*2 + 4*5
    tp::Extents other;
    other.record("d", 2, "doc.lyx:4");
    auto clash = [&] { return tp::relabel<double, "e", "d">(other, m, "doc.lyx:5"); };
    CHECK_THROWS_AS(clash(), std::runtime_error);
}

TEST_CASE("program: eye is the Kronecker delta of two labels and takes a trace") {
    tp::Extents ext;
    auto m = tp::load_csv<double, "k", "p">(ext, write_temp("eye.csv", "1,2,3\n4,5,6\n7,8,9\n"), "doc.lyx:1");
    auto d = tp::eye<double, "p", "q">(ext, "doc.lyx:2");
    CHECK(ext.at("q", "doc.lyx:3") == 3);  // q takes the extent of p
    auto dd = d.to_dynamic();
    CHECK(dd[0] == 1.0);
    CHECK(dd[1] == 0.0);
    CHECK(dd[4] == 1.0);
    // T = sum_{k,p} delta_{p,k} M_{k,p}: the trace, which a rename cannot write.
    auto dk = tp::eye<double, "p", "k">(ext, "doc.lyx:4");
    auto t = R"(T=\sum_{k,p}\mathrm{dl}_{p,k}M_{k,p})"_tex(bind<"dl">(dk), bind<"M">(m));
    CHECK(t.to_dynamic()[0] == doctest::Approx(15.0));
    tp::Extents none;
    auto unknown = [&] { return tp::eye<double, "a", "b">(none, "doc.lyx:5"); };
    CHECK_THROWS_AS(unknown(), std::runtime_error);
    tp::Extents two;
    two.record("a", 2, "doc.lyx:6");
    two.record("b", 3, "doc.lyx:7");
    auto clash = [&] { return tp::eye<double, "a", "b">(two, "doc.lyx:8"); };
    CHECK_THROWS_AS(clash(), std::runtime_error);
}
