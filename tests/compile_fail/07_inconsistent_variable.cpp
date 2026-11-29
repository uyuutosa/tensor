#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: two different subscript sets
int main() { auto e = R"(c_{ij} = a_{ij} + a_{i})"_tex; (void)e; }
