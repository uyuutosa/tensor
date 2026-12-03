#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
// EXPECT: upper on one side and lower on the other
int main() { auto e = R"(y^{i} = x^{i} + z_{i})"_tex; (void)e; }
