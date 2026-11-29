#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: repeated inside one subscript
int main() { auto e = R"(c = \sum_i a_{ii})"_tex; (void)e; }
