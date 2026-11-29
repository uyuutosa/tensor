#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: differs from the axis labels of the bound TypedTensor
int main() { TypedTensor<double,"batch","classes"> x{{1,1},{1}}; auto l = R"(l_{\mathsf{batch}} = \sum_{\mathsf{feature}} x_{batch,feature})"_tex(bind<"x">(x)); (void)l; }
