#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: sum over an index that does not occur
int main() { auto e = R"(c_{i} = \sum_{k} a_{i})"_tex; (void)e; }
