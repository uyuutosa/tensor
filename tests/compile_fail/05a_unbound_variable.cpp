#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: equation variable is not bound
int main() { TypedTensor<double,"i","j"> a{{1,1},{1}}; auto c = R"(c_{ik} = \sum_j a_{ij} b_{jk})"_tex(bind<"a">(a)); (void)c; }
