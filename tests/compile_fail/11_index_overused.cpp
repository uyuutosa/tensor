#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
// EXPECT: more than twice in one product
int main() { auto e = R"(q = x^{a} y_{a} z_{a})"_tex; (void)e; }
