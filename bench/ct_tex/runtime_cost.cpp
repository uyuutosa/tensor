// Run-time cost of evaluating a matrix product c_{ik} = \sum_j a_{ij} b_{jk}
// through four paths. Median of 30 timed runs after 5 warm-ups (ms).
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

#include "tensor/core/contract.hpp"
#include "tensor/tex/evaluate.hpp"
#include "tensor/tex/parser.hpp"
#include "tensor/tex/static.hpp"

using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;

template <class F>
double median_ms(F&& f) {
    for (int i = 0; i < 5; ++i) f();
    std::vector<double> t;
    for (int i = 0; i < 30; ++i) {
        auto t0 = std::chrono::steady_clock::now();
        f();
        t.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count());
    }
    std::nth_element(t.begin(), t.begin() + 15, t.end());
    return t[15];
}

int main() {
    std::printf("[\n");
    bool first = true;
    for (std::size_t n : {16, 32, 64, 128}) {
        std::vector<double> va(n * n), vb(n * n);
        for (std::size_t i = 0; i < n * n; ++i) {
            va[i] = 0.001 * static_cast<double>(i % 97);
            vb[i] = 0.002 * static_cast<double>(i % 89);
        }
        TypedTensor<double, "i", "j"> a{{n, n}, va};
        TypedTensor<double, "j", "k"> b{{n, n}, vb};
        auto da = a.to_dynamic();
        auto db = b.to_dynamic();
        volatile double sink = 0;
        double ct = median_ms([&] { auto c = R"(c_{ik} = \sum_{j} a_{ij} b_{jk})"_tex(bind<"a">(a), bind<"b">(b)); sink = sink + c[0]; });
        double dyn = median_ms([&] {
            std::map<std::string, tensor::core::DynamicTensor<double>, std::less<>> env{{"a", da}, {"b", db}};
            auto c = tensor::tex::ct::evaluate_dynamic<double>(R"(c_{ik} = \sum_{j} a_{ij} b_{jk})", env);
            sink = sink + c[0];
        });
        double core = median_ms([&] { auto c = tensor::core::contract(da, db); sink = sink + c[0]; });
        tensor::tex::Evaluator<double> ev;
        ev.bind("a", da);
        ev.bind("b", db);
        auto expr = tensor::tex::parse(R"(\sum_{j} {a_{ij} b_{jk}})");
        double rt = median_ms([&] { auto c = ev.evaluate(expr); sink = sink + c[0]; });
        std::printf("%s{\"n\": %zu, \"ct_literal_ms\": %.4f, \"ct_runtime_string_ms\": %.4f, "
                    "\"core_contract_ms\": %.4f, \"v1_runtime_evaluator_ms\": %.4f}",
                    first ? "" : ",\n", n, ct, dyn, core, rt);
        first = false;
    }
    std::printf("\n]\n");
}
