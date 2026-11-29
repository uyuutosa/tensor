// tex_eval — evaluate one named-tensor equation with tensor::tex::ct's
// run-time path (evaluate_dynamic: the SAME constexpr analyzer that the
// `_tex` literal runs inside the compiler).
//
// stdin:
//   <equation>\n
//   <nvars>\n
//   per variable: <name> <rank> (<label> <extent>)*rank <v0> <v1> ...\n
// stdout:
//   OK <rank> (<label> <extent>)*rank <values...>
//   ERR <message>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "tensor/tex/static.hpp"

using tensor::core::Axis;
using tensor::core::DynamicShape;
using tensor::core::DynamicTensor;

int main() {
    std::string eq;
    std::getline(std::cin, eq);
    std::size_t nvars = 0;
    std::cin >> nvars;
    std::map<std::string, DynamicTensor<double>, std::less<>> env;
    for (std::size_t v = 0; v < nvars; ++v) {
        std::string name;
        std::size_t rank = 0;
        std::cin >> name >> rank;
        std::vector<Axis> axes;
        std::size_t total = 1;
        for (std::size_t r = 0; r < rank; ++r) {
            std::string label;
            std::size_t ext = 0;
            std::cin >> label >> ext;
            axes.push_back(Axis{label, ext});
            total *= ext;
        }
        std::vector<double> data(total);
        for (auto& x : data) std::cin >> x;
        env.emplace(name, DynamicTensor<double>(DynamicShape(std::move(axes)), std::move(data)));
    }
    try {
        auto r = tensor::tex::ct::evaluate_dynamic<double>(eq, env);
        std::ostringstream os;
        os.precision(17);
        os << "OK " << r.shape().rank();
        for (auto const& ax : r.shape().axes()) os << ' ' << ax.label << ' ' << ax.extent;
        for (std::size_t i = 0; i < r.size(); ++i) os << ' ' << r[i];
        std::cout << os.str() << '\n';
    } catch (std::exception const& e) {
        std::cout << "ERR " << e.what() << '\n';
    }
    return 0;
}
