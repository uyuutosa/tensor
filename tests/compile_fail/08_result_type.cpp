#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: axis labels differ
int main() { TypedTensor<double,"b","c"> x{{1,1},{1}}; TypedTensor<double,"b"> l = R"(l_{c} = \sum_{b} x_{b,c})"_tex(bind<"x">(x)); (void)l; }  // summed the wrong axis
