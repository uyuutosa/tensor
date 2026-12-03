#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
// EXPECT: syntax error
int main() { auto e = R"(y_{i} = \prod_{k} x_{i,k})"_tex; (void)e; }
