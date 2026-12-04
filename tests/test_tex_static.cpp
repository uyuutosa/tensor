// Tests for tensor::tex::ct — compile-time type-checked LaTeX equations.
//
// Positive behaviour lives here; the compile-time REJECTIONS are tested by
// tests/compile_fail/ (each file must fail to compile with a given message).

#include <doctest/doctest.h>

#include <map>
#include <string>
#include <vector>

#include "tensor/core/dynamic_tensor.hpp"
#include "tensor/core/typed_tensor.hpp"
#include "tensor/tex/evaluate.hpp"
#include "tensor/tex/parser.hpp"
#include "tensor/tex/static.hpp"

using tensor::core::Axis;
using tensor::core::DynamicShape;
using tensor::core::DynamicTensor;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
using namespace tensor::tex::ct::literals;

namespace {
std::vector<double> iota(std::size_t n, double start = 1.0) {
    std::vector<double> v(n);
    for (std::size_t i = 0; i < n; ++i) v[i] = start + static_cast<double>(i);
    return v;
}
}  // namespace

// ─── The analyzer is constexpr: these run inside the compiler ────────────
static_assert(tensor::tex::ct::analyze(R"(c_{ik} = \sum_{j} a_{ij} b_{jk})").ok());
static_assert(tensor::tex::ct::analyze(R"(c_{ik} = a_{ij} b_{jk})").error ==
              tensor::tex::ct::Error::LhsRhsMismatch);
static_assert(tensor::tex::ct::analyze(R"(y_{b,f} = x_{b,f} + c_{f})").ok());
static_assert(tensor::tex::ct::analyze(R"(s = \sum_{\mathsf{dim}} q_{\mathsf{dim}})").lhs_idx.n == 0);

TEST_CASE("ct: outer product infers result labels from the LHS") {
    TypedTensor<double, "i"> a{{2}, {1, 2}};
    TypedTensor<double, "j"> b{{3}, {10, 20, 30}};
    TypedTensor<double, "i", "j"> c = R"(c_{ij} = a_i b_j)"_tex(bind<"a">(a), bind<"b">(b));
    CHECK(c.size() == 6);
    CHECK(c[0] == 10);
    CHECK(c[5] == 60);
    // LHS order decides the result's storage order.
    TypedTensor<double, "j", "i"> ct = R"(c_{ji} = a_i b_j)"_tex(bind<"a">(a), bind<"b">(b));
    CHECK(ct[1] == 20);  // (j=0, i=1) = 2 * 10
}

TEST_CASE("ct: matmul as an explicit sum") {
    TypedTensor<double, "i", "j"> a{{2, 3}, {1, 2, 3, 4, 5, 6}};
    TypedTensor<double, "j", "k"> b{{3, 2}, {1, 0, 0, 1, 1, 1}};
    auto c = R"(c_{ik} = \sum_{j} a_{ij} b_{jk})"_tex(bind<"a">(a), bind<"b">(b));
    static_assert(std::is_same_v<decltype(c), TypedTensor<double, "i", "k">>);
    CHECK(c[0] == 4);
    CHECK(c[1] == 5);
    CHECK(c[2] == 10);
    CHECK(c[3] == 11);
}

TEST_CASE("ct: attention scores are layout-independent (binding by name)") {
    // q stored (batch, head, query, dim); k stored (head, batch, dim, key).
    constexpr std::size_t B = 2, H = 3, Q = 4, K = 5, D = 6;
    TypedTensor<double, "batch", "head", "query", "dim"> q{{B, H, Q, D}, iota(B * H * Q * D)};
    std::vector<double> kv(B * H * K * D);
    // Fill k so that k[batch,head,key,dim] = 0.01 * (batch + 2 head + 3 key + 5 dim).
    for (std::size_t h = 0; h < H; ++h)
        for (std::size_t b = 0; b < B; ++b)
            for (std::size_t d = 0; d < D; ++d)
                for (std::size_t k = 0; k < K; ++k)
                    kv[((h * B + b) * D + d) * K + k] = 0.01 * static_cast<double>(b + 2 * h + 3 * k + 5 * d);
    TypedTensor<double, "head", "batch", "dim", "key"> k{{H, B, D, K}, kv};

    auto s = R"(s_{batch,head,query,key} = \sum_{\mathsf{dim}} q_{batch,head,query,dim} k_{batch,head,key,dim})"_tex(
        bind<"q">(q), bind<"k">(k));
    static_assert(std::is_same_v<decltype(s), TypedTensor<double, "batch", "head", "query", "key">>);

    // Reference by explicit loops.
    for (std::size_t b = 0; b < B; ++b)
        for (std::size_t h = 0; h < H; ++h)
            for (std::size_t qi = 0; qi < Q; ++qi)
                for (std::size_t ki = 0; ki < K; ++ki) {
                    double acc = 0;
                    for (std::size_t d = 0; d < D; ++d)
                        acc += q[((b * H + h) * Q + qi) * D + d] * kv[((h * B + b) * D + d) * K + ki];
                    CHECK(s[((b * H + h) * Q + qi) * K + ki] == doctest::Approx(acc));
                }
}

TEST_CASE("ct: reduction and broadcast add") {
    TypedTensor<double, "b", "c"> x{{2, 3}, {1, 2, 3, 4, 5, 6}};
    TypedTensor<double, "b"> l = R"(l_{b} = \sum_{c} x_{b,c})"_tex(bind<"x">(x));
    CHECK(l[0] == 6);
    CHECK(l[1] == 15);

    TypedTensor<double, "c"> bias{{3}, {100, 200, 300}};
    auto y = R"(y_{b,c} = x_{b,c} + w_{c})"_tex(bind<"x">(x), bind<"w">(bias));
    CHECK(y[0] == 101);
    CHECK(y[5] == 306);

    // Full reduction to a rank-0 tensor.
    auto total = R"(t = \sum_{b,c} x_{b,c})"_tex(bind<"x">(x));
    static_assert(decltype(total)::rank() == 0);
    CHECK(total[0] == 21);
}

TEST_CASE("ct: unary minus, subtraction, scalars, \\frac and \\sqrt") {
    TypedTensor<double, "i"> a{{3}, {1, 4, 9}};
    TypedTensor<double, "i"> b{{3}, {1, 1, 1}};
    auto d = R"(d_i = -a_i - b_i)"_tex(bind<"a">(a), bind<"b">(b));
    CHECK(d[2] == -10);
    auto r = R"(r_i = \frac{\sqrt{a_i}}{2})"_tex(bind<"a">(a));
    CHECK(r[1] == doctest::Approx(1.0));
    auto s = R"(s_i = 0.5 \cdot a_i)"_tex(bind<"a">(a));
    CHECK(s[2] == doctest::Approx(4.5));
    // GELU, tanh approximation (Hendrycks & Gimpel 2016); sqrt(2/pi) to the six decimal places kept.
    auto g = R"(g_i = 0.5 a_i (1 + \tanh{0.797885 (a_i + 0.044715 a_i a_i a_i)}))"_tex(bind<"a">(a));
    CHECK(g[0] == doctest::Approx(0.841192).epsilon(1e-5));
}

// Unsupported LaTeX operators are rejected, not misread as variables.
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \prod_{k} x_{i,k})").error == tensor::tex::ct::Error::Syntax);
// Rules: the signature is checked; an unknown \operatorname{f}( is an error, not a product.
static_assert(tensor::tex::ct::analyze(R"(x_{d} = \operatorname{solve}(A_{c,d}, b_{c}))").ok());
static_assert(tensor::tex::ct::analyze(R"(x_{d} = \operatorname{solve}(A_{c,d}, b_{e}))").error == tensor::tex::ct::Error::RuleSignature);
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \operatorname{foo}(x_{i}))").error == tensor::tex::ct::Error::Syntax);
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \operatorname{foo}_{i} x_{i})").ok());  // still a name
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \operatorname{pow}(x_{i}))").error == tensor::tex::ct::Error::Syntax);  // arity
// \max / \min bind like \sum and check their index the same way.
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \max_{k} x_{i,k})").ok());
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \min_{j} x_{i,k})").error == tensor::tex::ct::Error::SumIndexNotInBody);
static_assert(tensor::tex::ct::analyze(R"(m_{i} = \left[x_{i} > 0\right] [y_{i} \le z_{i}])").ok());
static_assert(tensor::tex::ct::analyze(R"(m_{i} = [x_{i} > y_{j}])").error == tensor::tex::ct::Error::LhsRhsMismatch);

static_assert(tensor::tex::ct::analyze(R"(y_{i} = \sigma_{i} x_{i})").ok());  // Greek letters are names
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \sigma_{i} x_{i})").vars[0].view() == "sigma");
static_assert(tensor::tex::ct::analyze(R"(y_{i} = \sigma_{j} x_{i})").error == tensor::tex::ct::Error::LhsRhsMismatch);

TEST_CASE("ct: \\max, \\min, Iverson brackets and \\arccos") {
    TypedTensor<double, "i", "k"> x{{2, 3}, {3, -1, 7, 0, 5, -2}};
    auto mx = R"(m_{i} = \max_{k} x_{i,k})"_tex(bind<"x">(x));
    CHECK(mx[0] == 7);
    CHECK(mx[1] == 5);
    auto mn = R"(m_{k} = \min_{i} x_{i,k})"_tex(bind<"x">(x));
    CHECK(mn[0] == 0);
    CHECK(mn[1] == -1);
    CHECK(mn[2] == -2);
    auto all = R"(m = \max_{i,k} x_{i,k})"_tex(bind<"x">(x));
    CHECK(all[0] == 7);
    // Indicator of the row maximum: [x >= max] picks the arg-max without an index operation.
    auto pick = R"(p_{i,k} = [x_{i,k} \ge m_{i}])"_tex(bind<"x">(x), bind<"m">(mx));
    CHECK(pick[2] == 1);
    CHECK(pick[0] == 0);
    CHECK(pick[4] == 1);
    auto band = R"(b_{i,k} = \left[x_{i,k} > 0\right] [x_{i,k} < 6])"_tex(bind<"x">(x));
    CHECK(band[0] == 1);
    CHECK(band[2] == 0);
    CHECK(band[3] == 0);
    CHECK(band[4] == 1);
    TypedTensor<double, "i"> c{{3}, {1, 0, -1}};
    auto th = R"(t_{i} = \arccos{c_{i}})"_tex(bind<"c">(c));
    CHECK(th[0] == doctest::Approx(0.0));
    CHECK(th[1] == doctest::Approx(1.5707963267948966));
    CHECK(th[2] == doctest::Approx(3.141592653589793));
    // A plain bracket is a group.
    auto g = R"(g_{i} = 2 [c_{i} + 1])"_tex(bind<"c">(c));
    CHECK(g[0] == 4);
}

TEST_CASE("ct: rules: elementwise functions, elliptic integrals, solve") {
    TypedTensor<double, "i"> m{{3}, {0.0, 0.5, 0.9}};
    auto k = R"(k_{i} = \operatorname{K}\left(m_{i}\right))"_tex(bind<"m">(m));
    auto e = R"(e_{i} = \operatorname{E}(m_{i}))"_tex(bind<"m">(m));
    CHECK(k[0] == doctest::Approx(1.5707963267948966));
    CHECK(k[1] == doctest::Approx(1.8540746773013719));
    CHECK(k[2] == doctest::Approx(2.5780921133481733));
    CHECK(e[1] == doctest::Approx(1.3506438810476755));
    CHECK(e[2] == doctest::Approx(1.1047747327040733));
    TypedTensor<double, "i"> x{{3}, {-2.0, 0.5, 3.0}};
    auto a = R"(a_{i} = \operatorname{abs}(x_{i}) + \operatorname{pow}(x_{i}, 2) + \operatorname{max}(x_{i}, 1))"_tex(bind<"x">(x));
    CHECK(a[0] == doctest::Approx(2 + 4 + 1));
    CHECK(a[1] == doctest::Approx(0.5 + 0.25 + 1));
    CHECK(a[2] == doctest::Approx(3 + 9 + 3));
    // solve: sum_d A_{c,d} x_d = b_c; the shared index c is the row (A is not symmetric).
    TypedTensor<double, "c", "d"> A{{2, 2}, {2, 1, 0, 3}};
    TypedTensor<double, "c"> b{{2}, {5, 6}};
    auto s = R"(s_{d} = \operatorname{solve}\left(A_{c,d}, b_{c}\right))"_tex(bind<"A">(A), bind<"b">(b));
    CHECK(s[0] == doctest::Approx(1.5));
    CHECK(s[1] == doctest::Approx(2.0));
    // ... and with the column shared instead: sum_c A_{c,d} y_c = b_d (the transpose).
    TypedTensor<double, "d"> bd{{2}, {4, 9}};
    auto t = R"(t_{c} = \operatorname{solve}\left(A_{c,d}, f_{d}\right))"_tex(bind<"A">(A), bind<"f">(bd));
    CHECK(t[0] == doctest::Approx(2.0));
    CHECK(t[1] == doctest::Approx((9 - 2.0) / 3));
    // Several right-hand sides at once.
    TypedTensor<double, "c", "n"> B{{2, 2}, {5, 2, 6, 3}};
    auto X = R"(X_{d,n} = \operatorname{solve}(A_{c,d}, B_{c,n}))"_tex(bind<"A">(A), bind<"B">(B));
    CHECK(X[0] == doctest::Approx(1.5));
    CHECK(X[3] == doctest::Approx(1.0));
}

TEST_CASE("ct: agrees with the runtime tex::Evaluator where both apply") {
    TypedTensor<double, "i", "j"> a{{2, 3}, iota(6)};
    TypedTensor<double, "j", "k"> b{{3, 4}, iota(12, -3)};
    auto c = R"(c_{ik} = \sum_{j} a_{ij} b_{jk})"_tex(bind<"a">(a), bind<"b">(b));

    tensor::tex::Evaluator<double> ev;
    ev.bind("a", a.to_dynamic());
    ev.bind("b", b.to_dynamic());
    auto ref = ev.evaluate(tensor::tex::parse(R"(\sum_{j} {a_{ij} b_{jk}})"));
    REQUIRE(ref.size() == c.size());
    auto refT = TypedTensor<double, "i", "k">::from_dynamic(ref);
    for (std::size_t n = 0; n < c.size(); ++n) CHECK(c[n] == doctest::Approx(refT[n]));
}

TEST_CASE("ct: the same analyzer runs at run time (gradual path)") {
    std::map<std::string, DynamicTensor<double>, std::less<>> env;
    env.emplace("x", DynamicTensor<double>(DynamicShape{Axis{"b", 2}, Axis{"c", 3}}, iota(6)));
    auto l = tensor::tex::ct::evaluate_dynamic<double>(R"(l_{b} = \sum_{c} x_{b,c})", env);
    CHECK(l[0] == 6);
    CHECK(l[1] == 15);
    // Every compile-time check has a run-time counterpart.
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(l_{b} = \sum_{b} x_{b,c})", env),
                    std::invalid_argument);
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(l_{b} = \sum_{c} x_{b,k})", env),
                    std::invalid_argument);
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(l_{b} = \sum_{c} y_{b,c})", env),
                    std::invalid_argument);
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(l_{b} = \sum_{c} x_{b,c} +)", env),
                    std::invalid_argument);
}

TEST_CASE("ct: extent mismatch on a shared name is a run-time error") {
    TypedTensor<double, "i"> a{{2}, {1, 2}};
    TypedTensor<double, "i"> b{{3}, {1, 2, 3}};
    CHECK_THROWS_AS(R"(c_i = a_i + b_i)"_tex(bind<"a">(a), bind<"b">(b)), std::invalid_argument);
}

TEST_CASE("TypedTensor::from_dynamic permutes by name and checks the label set") {
    DynamicTensor<double> d(DynamicShape{Axis{"j", 3}, Axis{"i", 2}}, iota(6));  // stored (j, i)
    auto t = TypedTensor<double, "i", "j">::from_dynamic(d);                    // want (i, j)
    CHECK(t[0] == 1);  // (i0, j0) = d(j0, i0)
    CHECK(t[1] == 3);  // (i0, j1) = d(j1, i0)
    CHECK(t[3] == 2);  // (i1, j0) = d(j0, i1)
    // Round trip.
    auto back = TypedTensor<double, "i", "j">::from_dynamic(t.to_dynamic());
    for (std::size_t n = 0; n < t.size(); ++n) CHECK(back[n] == t[n]);
    // Label set mismatch and rank mismatch throw.
    DynamicTensor<double> other(DynamicShape{Axis{"i", 2}, Axis{"k", 3}}, iota(6));
    using IJ = TypedTensor<double, "i", "j">;
    CHECK_THROWS_AS(IJ::from_dynamic(other), std::invalid_argument);
    DynamicTensor<double> rank1(DynamicShape{Axis{"i", 2}}, iota(2));
    CHECK_THROWS_AS(IJ::from_dynamic(rank1), std::invalid_argument);
}

// ─── Index heights: x_{i} lower, x^{i} upper; Einstein summation of pairs ──
static_assert(tensor::tex::ct::analyze(R"(v^{a} = A^{a}_{b} x^{b})").ok());
static_assert(tensor::tex::ct::analyze(R"(v^{a} = A^{a}_{b} x^{b})").lhs_idx.items[0].view() == "^a");
static_assert(tensor::tex::ct::analyze(R"(t = A^{i}_{i})").ok());
static_assert(tensor::tex::ct::analyze(R"(Q_{bd} = R^{a}{}_{bad})").ok());               // staggered scripts
static_assert(tensor::tex::ct::analyze(R"(y_{i} = x_{i} z_{i})").ok());                  // same height: elementwise
static_assert(tensor::tex::ct::analyze(R"(y^{i} = x^{i} z^{i})").ok());
static_assert(tensor::tex::ct::analyze(R"(s = \sum_{a} x^{a})").ok());                   // \sum binds either height
static_assert(tensor::tex::ct::analyze(R"(y = x^{i} + z_{i})").error ==
              tensor::tex::ct::Error::HeightMismatch);
static_assert(tensor::tex::ct::analyze(R"(y^{i} = \frac{x^{i}}{z_{i}})").error ==
              tensor::tex::ct::Error::HeightMismatch);
static_assert(tensor::tex::ct::analyze(R"(q = x^{a} y_{a} z_{a})").error ==
              tensor::tex::ct::Error::IndexOverused);
static_assert(tensor::tex::ct::analyze(R"(q_{a} = A^{a}_{a} z_{a})").error ==
              tensor::tex::ct::Error::IndexOverused);
static_assert(tensor::tex::ct::analyze(R"(q = \sum_{a} x^{a} y_{a})").error ==   // summed twice
              tensor::tex::ct::Error::SumIndexNotInBody);
// Numbers keep six decimal places; a nonzero digit beyond them is an error, not dropped.
static_assert(tensor::tex::ct::analyze(R"(y_{i} = 0.083333 x_{i})").ok());
static_assert(tensor::tex::ct::analyze(R"(y_{i} = 0.0833330 x_{i})").ok());                // a trailing zero
static_assert(tensor::tex::ct::analyze(R"(y_{i} = 0.0833333 x_{i})").error ==
              tensor::tex::ct::Error::NumberTooPrecise);
static_assert(tensor::tex::ct::analyze(R"(v_{a} = A^{a}_{b} x^{b})").error ==    // height is part of the name
              tensor::tex::ct::Error::LhsRhsMismatch);
static_assert(tensor::tex::ct::analyze(R"(y = x^{2})").error == tensor::tex::ct::Error::Syntax);  // not a power

TEST_CASE("ct: an upper and a lower index in a product are summed (Einstein)") {
    TypedTensor<double, "^a", "b"> A{{2, 3}, {1, 2, 3, 4, 5, 6}};
    TypedTensor<double, "^b"> x{{3}, {1, 0, 2}};
    auto v = R"(v^{a} = A^{a}_{b} x^{b})"_tex(bind<"A">(A), bind<"x">(x));
    static_assert(std::is_same_v<decltype(v), TypedTensor<double, "^a">>);
    CHECK(v[0] == 7);   // 1 + 0 + 3*2
    CHECK(v[1] == 16);  // 4 + 0 + 6*2
    // The same as the explicit sum over a lower-only spelling.
    TypedTensor<double, "a", "b"> Al{{2, 3}, {1, 2, 3, 4, 5, 6}};
    TypedTensor<double, "b"> xl{{3}, {1, 0, 2}};
    auto w = R"(w_{a} = \sum_{b} A_{a,b} x_{b})"_tex(bind<"A">(Al), bind<"x">(xl));
    CHECK(w[0] == v[0]);
    CHECK(w[1] == v[1]);
}

TEST_CASE("ct: chained contractions and a staggered Christoffel symbol") {
    TypedTensor<double, "^d", "b", "c"> G{{2, 2, 2}, {1, 2, 3, 4, 5, 6, 7, 8}};
    TypedTensor<double, "^b"> u{{2}, {1, 2}};
    TypedTensor<double, "^c"> w{{2}, {1, 2}};
    auto a = R"(a^{d} = -\Gamma^{d}{}_{bc} u^{b} w^{c})"_tex(bind<"Gamma">(G), bind<"u">(u), bind<"w">(w));
    CHECK(a[0] == -27);  // 1 + 2*2 + 3*2 + 4*4
    CHECK(a[1] == -63);  // 5 + 6*2 + 7*2 + 8*4
}

TEST_CASE("ct: a pair within one variable is a trace") {
    TypedTensor<double, "^i", "i"> M{{3, 3}, {1, 2, 3, 4, 5, 6, 7, 8, 9}};
    auto t = R"(t = M^{i}_{i})"_tex(bind<"M">(M));
    CHECK(t[0] == 15);
    TypedTensor<double, "^a", "b", "a", "d"> R{{2, 2, 2, 2}, iota(16)};
    auto Ric = R"(Q_{bd} = R^{a}{}_{bad})"_tex(bind<"R">(R));
    // Q_{bd} = R(0,b,0,d) + R(1,b,1,d); flat offset 8a + 4b + 2a' + d, value offset + 1.
    CHECK(Ric[0] == (1 + 0) + (1 + 8 + 2));      // b=0,d=0
    CHECK(Ric[3] == (1 + 4 + 1) + (1 + 8 + 4 + 2 + 1));  // b=1,d=1
}

TEST_CASE("ct: index heights at run time (evaluate_dynamic)") {
    std::map<std::string, DynamicTensor<double>, std::less<>> env;
    env.emplace("A", DynamicTensor<double>(DynamicShape{Axis{"^a", 2}, Axis{"b", 2}}, {1, 2, 3, 4}));
    env.emplace("x", DynamicTensor<double>(DynamicShape{Axis{"^b", 2}}, {1, 1}));
    auto v = tensor::tex::ct::evaluate_dynamic<double>(R"(v^{a} = A^{a}_{b} x^{b})", env);
    CHECK(v.shape().axes()[0].label == "^a");
    CHECK(v.data()[0] == 3);
    CHECK(v.data()[1] == 7);
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(v = A^{a}_{b} + x^{b})", env),
                    std::invalid_argument);
    // A lower-labelled tensor does not bind to an upper index.
    env.erase("x");
    env.emplace("x", DynamicTensor<double>(DynamicShape{Axis{"b", 2}}, {1, 1}));
    CHECK_THROWS_AS(tensor::tex::ct::evaluate_dynamic<double>(R"(v^{a} = A^{a}_{b} x^{b})", env),
                    std::invalid_argument);
}
