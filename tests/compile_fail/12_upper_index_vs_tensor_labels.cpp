#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: differs from the axis labels of the bound TypedTensor
// x^{b} is an upper index; a tensor labelled "b" (lower) does not bind to it.
int main() {
    TypedTensor<double, "^a", "b"> A{{2, 2}, {1, 2, 3, 4}};
    TypedTensor<double, "b"> x{{2}, {1, 1}};
    auto v = R"(v^{a} = A^{a}_{b} x^{b})"_tex(bind<"A">(A), bind<"x">(x));
    (void)v;
}
