#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: bound name does not occur
int main() { TypedTensor<double,"i"> a{{1},{1}}; auto c = R"(c_{i} = a_{i})"_tex(bind<"a">(a), bind<"z">(a)); (void)c; }
