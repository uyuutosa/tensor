#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT: free indices of the right-hand side differ
int main() { auto e = R"(c_{ik} = a_{ij} b_{jk})"_tex; (void)e; }  // forgot \sum_j
