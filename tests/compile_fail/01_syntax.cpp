#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: syntax error
int main() { auto e = R"(c_{ij} = a_{ij} +)"_tex; (void)e; }
