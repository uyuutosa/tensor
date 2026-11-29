"""Generate a translation unit with N distinct equations, either as `_tex`
compile-time literals (mode=ct) or as runtime-parsed strings evaluated by
the same analyzer at run time (mode=rt)."""
import sys

mode, n = sys.argv[1], int(sys.argv[2])
print("#include <tensor/tex/static.hpp>")
print("#include <map>\n#include <string>\n#include <vector>")
print("using namespace tensor::tex::ct::literals;\nusing tensor::core::TypedTensor;\nusing tensor::tex::ct::bind;")
print("double run() {\n  double acc = 0;")
for k in range(n):
    a, b, c = f"i{k}", f"j{k}", f"k{k}"
    eq = rf"c_{{{a},{c}}} = \sum_{{\mathsf{{{b}}}}} a_{{{a},{b}}} b_{{{b},{c}}}"
    print(f'  {{ TypedTensor<double, "{a}", "{b}"> A{{{{2, 2}}, std::vector<double>(4, 1.0)}};')
    print(f'    TypedTensor<double, "{b}", "{c}"> B{{{{2, 2}}, std::vector<double>(4, 1.0)}};')
    if mode == "ct":
        print(f'    auto C = R"({eq})"_tex(bind<"a">(A), bind<"b">(B)); acc += C[0]; }}')
    else:
        print('    std::map<std::string, tensor::core::DynamicTensor<double>, std::less<>> env;')
        print('    env.emplace("a", A.to_dynamic()); env.emplace("b", B.to_dynamic());')
        print(f'    auto C = tensor::tex::ct::evaluate_dynamic<double>(R"({eq})", env); acc += C[0]; }}')
print("  return acc;\n}\nint main() { return run() > 0 ? 0 : 1; }")
