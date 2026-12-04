// tensor::tex::ct — "the equation is the type".
//
// A LaTeX equation written in named-tensor notation, e.g.
//
//     using namespace tensor::tex::ct::literals;
//     constexpr auto loss = R"(l_{b} = \sum_{c} x_{b,c})"_tex;
//     TypedTensor<double, "b"> l = loss(bind<"x">(x));
//
// is parsed by a constexpr parser. Through the literal-operator template the
// parse and the index analysis run inside the C++ compiler, so an equation
// whose indices are inconsistent does not compile. Binding the equation to
// TypedTensor values additionally checks, at compile time, that every
// variable's subscript set equals the axis-label set declared in the C++ type
// of the tensor bound to it, and the result type's labels are inferred from
// the left-hand side.
//
// The same parser and analyzer are ordinary constexpr functions, so they also
// run at run time for equations held in runtime strings and bound to
// DynamicTensor values (`evaluate_dynamic`). One checker, two binding times.
//
// Semantics (named-tensor notation, Chiang, Rush & Barak, TMLR 2023):
//   * indices are axis NAMES; operands are matched by name, not position;
//   * +, -, juxtaposition / \cdot / * / \times, / and \frac broadcast over
//     the union of the operands' index names;
//   * summation is explicit: \sum_{k} removes k. A repeated index WITHOUT
//     \sum is elementwise, as long as it has the same height both times;
//   * an index has a height: `x_{i}` is a lower (covariant) index, `x^{i}` an
//     upper (contravariant) one, and the height is part of the axis label
//     (the upper index i is the label "^i", so TypedTensor<double, "^i">).
//     An upper and a lower index of the same name in one product are summed
//     (Einstein's convention): `v^{a} = A^{a}_{b} x^{b}`. The same pair within
//     one variable is a trace: `t = A^{i}_{i}`. Only products contract; adding,
//     dividing or comparing an upper index with a lower one is an error, and so
//     is an index that occurs more than twice in one product;
//   * the result's axes are ordered as written in the left-hand subscript.
//
// Grammar (whitespace ignored):
//   equation := indexed '=' expr
//   expr     := term (('+'|'-') term)*
//   term     := unary (('*'|'\cdot'|'\times'|'/'|<juxtaposition>) unary)*
//   unary    := '-' unary | '\sum' sub term | factor
//   factor   := '(' expr ')' | '{' expr '}' | '\left(' expr '\right)'
//             | '\frac' '{' expr '}' '{' expr '}'
//             | ('\exp'|'\log'|'\sqrt'|'\tanh'|'\sin'|'\cos') (group | factor)
//             | number | indexed
//   indexed  := name script*        (script := sub | sup | '{}', e.g. T^{a}{}_{b})
//   name     := letter | '\' greek-or-macro | ('\mathrm'|'\mathbf'|'\text'|'\operatorname') '{' word '}'
//   sub      := '_' letter | '_' '{' letters '}' | '_' '{' word (',' word)* '}'
//   sup      := '^' with the same forms (letters only: `x^{2}` is not a power)
// In `_{ij}` every character is one index; with a comma, `_{batch,head}`
// names are words.
//
// Fixed capacities (kMax*) bound equation size; exceeding them is a
// diagnosed error, not undefined behaviour.

#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#ifdef _OPENMP
#include <omp.h>
#endif
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>
#include <vector>

#include "tensor/core/axis.hpp"
#include "tensor/core/dynamic_shape.hpp"
#include "tensor/core/dynamic_tensor.hpp"
#include "tensor/core/label_tag.hpp"
#include "tensor/core/typed_tensor.hpp"

namespace tensor::tex::ct {

inline constexpr std::size_t kMaxName = 16;    // characters per name (incl. terminator slot)
inline constexpr std::size_t kMaxIdx = 8;      // indices per set
inline constexpr std::size_t kMaxNodes = 48;   // AST nodes per equation
inline constexpr std::size_t kMaxVars = 16;    // distinct variables

// ─── Small structural value types (usable as NTTP members) ───────────────

struct Name {
    char s[kMaxName]{};
    std::size_t n = 0;

    [[nodiscard]] constexpr std::string_view view() const noexcept { return {s, n}; }
    constexpr bool push(char c) noexcept {
        if (n + 1 >= kMaxName) return false;
        s[n++] = c;
        return true;
    }
    [[nodiscard]] constexpr bool operator==(Name const& o) const noexcept {
        return view() == o.view();
    }
};

[[nodiscard]] constexpr Name make_name(std::string_view v) noexcept {
    Name r{};
    for (char c : v) {
        if (!r.push(c)) break;
    }
    return r;
}

// Ordered set of index names (insertion order preserved; used for the LHS
// order of the result).
struct IndexSet {
    Name items[kMaxIdx]{};
    std::size_t n = 0;

    [[nodiscard]] constexpr bool contains(Name const& x) const noexcept {
        for (std::size_t i = 0; i < n; ++i) {
            if (items[i] == x) return true;
        }
        return false;
    }
    // Returns false on capacity overflow.
    constexpr bool insert(Name const& x) noexcept {
        if (contains(x)) return true;
        if (n >= kMaxIdx) return false;
        items[n++] = x;
        return true;
    }
    [[nodiscard]] constexpr bool same_set(IndexSet const& o) const noexcept {
        if (n != o.n) return false;
        for (std::size_t i = 0; i < n; ++i) {
            if (!o.contains(items[i])) return false;
        }
        return true;
    }
};

[[nodiscard]] constexpr IndexSet set_union(IndexSet a, IndexSet const& b, bool& ok) noexcept {
    for (std::size_t i = 0; i < b.n; ++i) ok = a.insert(b.items[i]) && ok;
    return a;
}

[[nodiscard]] constexpr IndexSet set_minus(IndexSet const& a, IndexSet const& b) noexcept {
    IndexSet r{};
    for (std::size_t i = 0; i < a.n; ++i) {
        if (!b.contains(a.items[i])) r.insert(a.items[i]);
    }
    return r;
}

// Index heights. An upper index is stored with a leading '^' ("^i"); its base
// is the name without it ("i"), and its flip is the same name at the other height.
[[nodiscard]] constexpr bool is_upper(Name const& x) noexcept { return x.n > 0 && x.s[0] == '^'; }
[[nodiscard]] constexpr Name base_of(Name const& x) noexcept {
    return is_upper(x) ? make_name(x.view().substr(1)) : x;
}
[[nodiscard]] constexpr Name flip(Name const& x) noexcept {
    if (is_upper(x)) return base_of(x);
    Name r{};
    r.push('^');
    for (char c : x.view()) r.push(c);
    return r;
}
// Base names of the indices of `a` that occur in `b` at the other height.
[[nodiscard]] constexpr IndexSet opposite_pairs(IndexSet const& a, IndexSet const& b) noexcept {
    IndexSet r{};
    for (std::size_t i = 0; i < a.n; ++i) {
        if (b.contains(flip(a.items[i]))) r.insert(base_of(a.items[i]));
    }
    return r;
}
// Remove both heights of each base name in `bases`.
[[nodiscard]] constexpr IndexSet minus_bases(IndexSet const& a, IndexSet const& bases) noexcept {
    IndexSet r{};
    for (std::size_t i = 0; i < a.n; ++i) {
        if (!bases.contains(base_of(a.items[i]))) r.insert(a.items[i]);
    }
    return r;
}

enum class Kind : unsigned char {
    Var, Num, Add, Sub, Mul, Div, Neg, Sum, Exp, Log, Sqrt, Tanh, Sin, Cos,
    Max, Min,        // \max_{i} / \min_{i}: reduce over the bound indices, like \sum
    Arccos,
    Lt, Le, Gt, Ge,  // Iverson bracket [a < b]: 1 where the comparison holds, else 0
    Call,            // \operatorname{f}\left(x, y\right): a rule from kRules (id in Node::num)
};

// ─── Operation rules ─────────────────────────────────────────────────────
// A rule is a named operation with an index signature (how the free indices of
// the result follow from those of the arguments, checked at compile time) and an
// implementation (detail::eval_call). Elementwise rules keep the union of their
// arguments' indices; solve(A_{c,d}, b_{c,...}) contracts the index the two share.
enum class Sig : unsigned char { Elementwise, Solve };
struct Rule {
    std::string_view name;
    int arity;
    Sig sig;
};
inline constexpr Rule kRules[] = {
    {"abs", 1, Sig::Elementwise},   {"sign", 1, Sig::Elementwise},  {"floor", 1, Sig::Elementwise},
    {"ceil", 1, Sig::Elementwise},  {"erf", 1, Sig::Elementwise},
    {"K", 1, Sig::Elementwise},     // complete elliptic integral of the first kind, parameter m = k^2
    {"E", 1, Sig::Elementwise},     // ... of the second kind
    {"pow", 2, Sig::Elementwise},   {"atan2", 2, Sig::Elementwise}, {"hypot", 2, Sig::Elementwise},
    {"max", 2, Sig::Elementwise},   {"min", 2, Sig::Elementwise},
    {"solve", 2, Sig::Solve},       // x_{d} with sum_d A_{c,d} x_{d} = b_{c} (c: the index A and b share)
};
[[nodiscard]] constexpr int find_rule(std::string_view name) noexcept {
    for (int i = 0; i < static_cast<int>(std::size(kRules)); ++i) {
        if (kRules[i].name == name) return i;
    }
    return -1;
}

struct Node {
    Kind kind = Kind::Num;
    Name var{};          // Var: variable name
    IndexSet idx{};      // Var: subscript; Sum: bound indices; Mul: base names it contracts
    long long num = 0;   // Num: value * kNumScale (integer so the type stays structural & exact)
    int a = -1;          // first child
    int b = -1;          // second child
    int c = -1;          // third child (rules with three arguments)
    IndexSet free{};     // free indices of this subtree (filled by analysis)
};

inline constexpr long long kNumScale = 1'000'000;

// Error codes, in the order the checks run.
enum class Error : unsigned char {
    None,
    Syntax,                 // 1
    SumIndexNotInBody,      // 2
    LhsRhsMismatch,         // 3
    RepeatedIndex,          // 4
    InconsistentVariable,   // 7 (same variable, two subscript sets)
    LhsVariableOnRhs,
    Capacity,
    RuleSignature,          // a rule's arguments do not have the indices its signature needs
    HeightMismatch,         // an upper and a lower index of one name added, divided or compared
    IndexOverused,          // an index occurs more than twice in one product
    NumberTooPrecise,       // a number has a nonzero digit after the last decimal place kept
};

struct Equation {
    Node nodes[kMaxNodes]{};
    int count = 0;
    int root = -1;
    Name lhs_var{};
    IndexSet lhs_idx{};

    // Variables of the right-hand side with their (single) subscript set.
    Name vars[kMaxVars]{};
    IndexSet var_idx[kMaxVars]{};
    std::size_t nvars = 0;

    // Diagnostics.
    Error error = Error::None;
    std::size_t error_pos = 0;   // byte offset into the source (syntax errors)
    Name error_name{};           // offending index or variable
    IndexSet missing{};          // LhsRhsMismatch: on LHS, not free on RHS
    IndexSet extra{};            // LhsRhsMismatch: free on RHS, not on LHS

    [[nodiscard]] constexpr bool ok() const noexcept { return error == Error::None; }

    [[nodiscard]] constexpr int var_slot(Name const& v) const noexcept {
        for (std::size_t i = 0; i < nvars; ++i) {
            if (vars[i] == v) return static_cast<int>(i);
        }
        return -1;
    }
};

// ─── Parser ──────────────────────────────────────────────────────────────

namespace detail {

[[nodiscard]] constexpr bool is_alpha(char c) noexcept {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}
[[nodiscard]] constexpr bool is_digit(char c) noexcept { return c >= '0' && c <= '9'; }
[[nodiscard]] constexpr bool is_word(char c) noexcept {
    return is_alpha(c) || is_digit(c) || c == '_';
}

class Parser {
public:
    constexpr explicit Parser(std::string_view src) noexcept : s_(src) {}

    constexpr Equation run() noexcept {
        skip_ws();
        int lhs = parse_indexed();
        if (failed()) return eq_;
        eq_.lhs_var = eq_.nodes[lhs].var;
        eq_.lhs_idx = eq_.nodes[lhs].idx;
        eq_.count = 0;  // the LHS node is not part of the RHS tree
        skip_ws();
        if (!eat('=')) return fail_syntax();
        int rhs = parse_expr();
        if (failed()) return eq_;
        skip_ws();
        if (p_ != s_.size()) return fail_syntax();
        eq_.root = rhs;
        return eq_;
    }

private:
    std::string_view s_;
    std::size_t p_ = 0;
    Equation eq_{};

    [[nodiscard]] constexpr bool failed() const noexcept { return eq_.error != Error::None; }
    constexpr Equation fail_syntax() noexcept {
        if (!failed()) {
            eq_.error = Error::Syntax;
            eq_.error_pos = p_;
        }
        return eq_;
    }
    constexpr int fail_syntax_i() noexcept {
        fail_syntax();
        return -1;
    }

    constexpr void skip_ws() noexcept {
        while (p_ < s_.size()) {
            char c = s_[p_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                ++p_;
            } else if (c == '\\' && p_ + 1 < s_.size() &&
                       (s_[p_ + 1] == ',' || s_[p_ + 1] == ';' || s_[p_ + 1] == '!' ||
                        s_[p_ + 1] == ' ')) {
                p_ += 2;  // LaTeX spacing commands
            } else {
                break;
            }
        }
    }
    [[nodiscard]] constexpr char peek() const noexcept { return p_ < s_.size() ? s_[p_] : '\0'; }
    constexpr bool eat(char c) noexcept {
        skip_ws();
        if (peek() == c) {
            ++p_;
            return true;
        }
        return false;
    }
    // Match a backslash command exactly (not as a prefix of a longer name).
    constexpr bool eat_cmd(std::string_view cmd) noexcept {
        skip_ws();
        if (s_.substr(p_, cmd.size()) != cmd) return false;
        std::size_t e = p_ + cmd.size();
        if (e < s_.size() && is_alpha(s_[e])) return false;
        p_ = e;
        return true;
    }

    constexpr int new_node(Node const& n) noexcept {
        if (eq_.count >= static_cast<int>(kMaxNodes)) {
            if (!failed()) eq_.error = Error::Capacity;
            return -1;
        }
        eq_.nodes[eq_.count] = n;
        return eq_.count++;
    }
    constexpr int binary(Kind k, int a, int b) noexcept {
        Node n{};
        n.kind = k;
        n.a = a;
        n.b = b;
        return new_node(n);
    }

    constexpr int parse_expr() noexcept {
        int lhs = parse_term();
        while (!failed()) {
            skip_ws();
            if (eat('+')) {
                int rhs = parse_term();
                if (failed()) return -1;
                lhs = binary(Kind::Add, lhs, rhs);
            } else if (peek() == '-') {
                ++p_;
                int rhs = parse_term();
                if (failed()) return -1;
                lhs = binary(Kind::Sub, lhs, rhs);
            } else {
                break;
            }
        }
        return lhs;
    }

    // Does the next token start a factor (for juxtaposition)?
    [[nodiscard]] constexpr bool starts_factor() noexcept {
        skip_ws();
        char c = peek();
        if (is_alpha(c) || is_digit(c) || c == '(' || c == '{' || c == '[') return true;
        if (c == '\\') {
            std::size_t save = p_;
            bool closer = eat_cmd("\\right") || eat_cmd("\\cdot") || eat_cmd("\\times") || eat_cmd("\\leq") ||
                          eat_cmd("\\le") || eat_cmd("\\geq") || eat_cmd("\\ge") || eat_cmd("\\lt") || eat_cmd("\\gt");
            p_ = save;
            return !closer;
        }
        return false;
    }

    constexpr int parse_term() noexcept {
        int lhs = parse_unary();
        while (!failed()) {
            skip_ws();
            if (eat('*') || eat_cmd("\\cdot") || eat_cmd("\\times")) {
                int rhs = parse_unary();
                if (failed()) return -1;
                lhs = binary(Kind::Mul, lhs, rhs);
            } else if (eat('/')) {
                int rhs = parse_unary();
                if (failed()) return -1;
                lhs = binary(Kind::Div, lhs, rhs);
            } else if (starts_factor()) {
                int rhs = parse_unary();
                if (failed()) return -1;
                lhs = binary(Kind::Mul, lhs, rhs);
            } else {
                break;
            }
        }
        return lhs;
    }

    constexpr int parse_unary() noexcept {
        skip_ws();
        if (peek() == '-') {
            ++p_;
            int a = parse_unary();
            if (failed()) return -1;
            Node n{};
            n.kind = Kind::Neg;
            n.a = a;
            return new_node(n);
        }
        if (eat_cmd("\\sum")) {
            Node n{};
            n.kind = Kind::Sum;
            if (!parse_subscript(n.idx, /*required=*/true)) return fail_syntax_i();
            // \sum binds the rest of the product (conventional reading).
            int body = parse_term();
            if (failed()) return -1;
            n.a = body;
            return new_node(n);
        }
        for (auto [cmd, k] : {std::pair{std::string_view{"\\max"}, Kind::Max}, std::pair{std::string_view{"\\min"}, Kind::Min}}) {
            if (eat_cmd(cmd)) {
                Node n{};
                n.kind = k;
                if (!parse_subscript(n.idx, /*required=*/true)) return fail_syntax_i();
                int body = parse_term();  // binds like \sum
                if (failed()) return -1;
                n.a = body;
                return new_node(n);
            }
        }
        return parse_factor();
    }

    constexpr int parse_group_or_factor() noexcept {
        skip_ws();
        if (peek() == '{') {
            ++p_;
            int e = parse_expr();
            if (failed()) return -1;
            if (!eat('}')) return fail_syntax_i();
            return e;
        }
        return parse_factor();
    }

    constexpr int parse_factor() noexcept {
        skip_ws();
        char c = peek();
        if (c == '(' || c == '{') {
            char close = c == '(' ? ')' : '}';
            ++p_;
            int e = parse_expr();
            if (failed()) return -1;
            if (!eat(close)) return fail_syntax_i();
            return e;
        }
        if (c == '[') {
            ++p_;
            return parse_bracket(/*left_right=*/false);
        }
        if (eat_cmd("\\left")) {
            skip_ws();
            if (eat('[')) return parse_bracket(/*left_right=*/true);
            if (!eat('(')) return fail_syntax_i();
            int e = parse_expr();
            if (failed()) return -1;
            if (!eat_cmd("\\right") || !eat(')')) return fail_syntax_i();
            return e;
        }
        if (eat_cmd("\\frac")) {
            skip_ws();
            if (peek() != '{') return fail_syntax_i();
            int num = parse_group_or_factor();
            if (failed()) return -1;
            skip_ws();
            if (peek() != '{') return fail_syntax_i();
            int den = parse_group_or_factor();
            if (failed()) return -1;
            return binary(Kind::Div, num, den);
        }
        if (eat_cmd("\\exp")) return unary_fn(Kind::Exp);
        if (eat_cmd("\\log")) return unary_fn(Kind::Log);
        if (eat_cmd("\\sqrt")) return unary_fn(Kind::Sqrt);
        if (eat_cmd("\\tanh")) return unary_fn(Kind::Tanh);
        if (eat_cmd("\\sin")) return unary_fn(Kind::Sin);
        if (eat_cmd("\\cos")) return unary_fn(Kind::Cos);
        if (eat_cmd("\\arccos")) return unary_fn(Kind::Arccos);
        if (is_digit(c)) return parse_number();
        if (int call = parse_call(); call != -2) return call;
        return parse_indexed();
    }

    // After '[' (or '\\left['): an Iverson bracket [a < b] (also \\le, >, \\ge, \\lt, \\gt, \\leq, \\geq),
    // or a plain group [a] when no comparison follows.
    constexpr int parse_bracket(bool left_right) noexcept {
        int a = parse_expr();
        if (failed()) return -1;
        skip_ws();
        Kind k = Kind::Num;
        bool cmp = true;
        if (eat('<')) k = eat('=') ? Kind::Le : Kind::Lt;
        else if (eat('>')) k = eat('=') ? Kind::Ge : Kind::Gt;
        else if (eat_cmd("\\leq") || eat_cmd("\\le")) k = Kind::Le;
        else if (eat_cmd("\\geq") || eat_cmd("\\ge")) k = Kind::Ge;
        else if (eat_cmd("\\lt")) k = Kind::Lt;
        else if (eat_cmd("\\gt")) k = Kind::Gt;
        else cmp = false;
        int e = a;
        if (cmp) {
            int b = parse_expr();
            if (failed()) return -1;
            e = binary(k, a, b);
        }
        if (left_right && !eat_cmd("\\right")) return fail_syntax_i();
        if (!eat(']')) return fail_syntax_i();
        return e;
    }

    // \operatorname{f}( ... ) with f in kRules. Returns -2 (and consumes nothing) when
    // the input is not a call, so \operatorname{name} alone stays a variable name.
    constexpr int parse_call() noexcept {
        std::size_t const save = p_;
        if (!eat_cmd("\\operatorname")) return -2;
        Name fn{};
        if (!eat('{') || !parse_word(fn) || !eat('}')) {
            p_ = save;
            return -2;
        }
        int const id = find_rule(fn.view());
        skip_ws();
        bool const lr = eat_cmd("\\left");
        if (!eat('(')) {
            p_ = save;
            return -2;
        }
        if (id < 0) return fail_syntax_i();  // \operatorname{f}(...) with no rule f: not a product
        int args[3] = {-1, -1, -1};
        int n = 0;
        for (;;) {
            if (n == 3) return fail_syntax_i();
            args[n++] = parse_expr();
            if (failed()) return -1;
            skip_ws();
            if (eat(',')) continue;
            break;
        }
        if (lr && !eat_cmd("\\right")) return fail_syntax_i();
        if (!eat(')')) return fail_syntax_i();
        if (n != kRules[id].arity) return fail_syntax_i();
        Node node{};
        node.kind = Kind::Call;
        node.num = id;
        node.var = fn;
        node.a = args[0];
        node.b = args[1];
        node.c = args[2];
        return new_node(node);
    }

    constexpr int unary_fn(Kind k) noexcept {
        int a = parse_group_or_factor();
        if (failed()) return -1;
        Node n{};
        n.kind = k;
        n.a = a;
        return new_node(n);
    }

    constexpr int parse_number() noexcept {
        std::size_t const start = p_;
        long long whole = 0;
        while (is_digit(peek())) whole = whole * 10 + (s_[p_++] - '0');
        long long frac = 0;
        long long scale = kNumScale;
        if (peek() == '.') {
            ++p_;
            while (is_digit(peek())) {
                if (scale > 1) {
                    scale /= 10;
                    frac += (s_[p_] - '0') * scale;
                } else if (s_[p_] != '0' && !failed()) {
                    // A number is kept with kNumScale (six decimal places); a
                    // digit beyond them would be dropped without a word.
                    eq_.error = Error::NumberTooPrecise;
                    eq_.error_pos = start;
                }
                ++p_;
            }
        }
        Node n{};
        n.kind = Kind::Num;
        n.num = whole * kNumScale + frac;
        return new_node(n);
    }

    constexpr bool parse_word(Name& out) noexcept {
        skip_ws();
        if (!is_alpha(peek())) return false;
        while (is_word(peek())) {
            if (!out.push(s_[p_++])) {
                if (!failed()) eq_.error = Error::Capacity;
                return false;
            }
        }
        return true;
    }

    // LaTeX command names are letters only (`\alpha_i` is \alpha then _i).
    constexpr bool parse_cmd(Name& out) noexcept {
        if (!is_alpha(peek())) return false;
        while (is_alpha(peek())) {
            if (!out.push(s_[p_++])) {
                if (!failed()) eq_.error = Error::Capacity;
                return false;
            }
        }
        return true;
    }

    constexpr bool parse_name(Name& out) noexcept {
        skip_ws();
        if (peek() == '\\') {
            ++p_;
            Name cmd{};
            if (!parse_cmd(cmd)) return false;
            std::string_view v = cmd.view();
            if (v == "mathrm" || v == "mathbf" || v == "text" || v == "operatorname" ||
                v == "mathit" || v == "boldsymbol") {
                if (!eat('{')) return false;
                if (!parse_word(out)) return false;
                return eat('}');
            }
            // Reserved commands, and LaTeX operators whose semantics are not
            // supported (\max, \arg, ...): rejected rather than silently read
            // as a variable named "max" multiplied by its argument.
            constexpr std::string_view reserved[] = {
                "sum", "frac", "left", "right", "cdot", "times", "exp", "log", "sqrt", "tanh", "sin",
                "cos", "max", "min", "sup", "inf", "arg", "argmax", "argmin", "lim", "det", "ln",
                "prod", "int", "softmax"};
            for (auto r : reserved) {
                if (v == r) return false;
            }
            out = cmd;  // Greek letters and other single macros: \alpha -> "alpha"
            return true;
        }
        if (!is_alpha(peek())) return false;
        out.push(s_[p_++]);  // a bare variable is ONE letter (LaTeX juxtaposition)
        return true;
    }

    // Parse `_x`, `_{xyz}` or `_{word,word}` into `out`. Repeated indices are
    // recorded (not deduplicated) through `repeated`. With mark '^' the same
    // forms are a superscript, and each name is stored as an upper index ("^x").
    constexpr bool parse_subscript(IndexSet& out, bool required, Name* repeated = nullptr,
                                   char mark = '_') noexcept {
        skip_ws();
        if (peek() != mark) return !required;
        ++p_;
        skip_ws();
        bool const up = mark == '^';
        auto start = [&]() constexpr {
            Name nm{};
            if (up) nm.push('^');
            return nm;
        };
        auto add = [&](Name const& nm) constexpr {
            if (out.contains(nm)) {
                if (repeated != nullptr && repeated->n == 0) *repeated = nm;
                return true;
            }
            if (!out.insert(nm)) {
                if (!failed()) eq_.error = Error::Capacity;
                return false;
            }
            return true;
        };
        if (peek() != '{') {
            if (!is_alpha(peek()) && (up || !is_digit(peek()))) return false;
            Name nm = start();
            nm.push(s_[p_++]);
            return add(nm);
        }
        ++p_;
        // Inside braces: with a comma, bare words are names (`_{batch,head}`);
        // without one, each character is an index (`_{ij}`). A name may
        // always be wrapped: `_{\mathsf{dim}}`, `\mathrm`, `\text`, `\name`.
        std::size_t close = s_.find('}', p_);
        if (close == std::string_view::npos) return false;
        bool words = s_.substr(p_, close - p_).find(',') != std::string_view::npos;
        while (true) {
            skip_ws();
            char c = peek();
            if (c == '}' || p_ >= s_.size()) break;
            if (c == ',') {
                ++p_;
                continue;
            }
            Name nm = start();
            if (c == '\\') {
                ++p_;
                Name cmd{};
                if (!parse_cmd(cmd)) return false;
                std::string_view v = cmd.view();
                if (v == "mathsf" || v == "mathrm" || v == "text" || v == "name" ||
                    v == "mathit" || v == "textsf") {
                    if (!eat('{') || !parse_word(nm) || !eat('}')) return false;
                } else {
                    for (char ch : v) {  // \alpha etc.
                        if (!nm.push(ch)) return false;
                    }
                }
            } else if (words) {
                if (!parse_word(nm)) return false;
            } else if (is_alpha(c) || (!up && is_digit(c))) {
                nm.push(c);
                ++p_;
            } else {
                return false;
            }
            if (!add(nm)) return false;
        }
        return eat('}');
    }

    // `{}` that only separates scripts, as in T^{a}{}_{b}.
    [[nodiscard]] constexpr bool at_empty_group_before_script() noexcept {
        skip_ws();
        if (peek() != '{') return false;
        std::size_t q = p_ + 1;
        while (q < s_.size() && s_[q] == ' ') ++q;
        if (q >= s_.size() || s_[q] != '}') return false;
        ++q;
        while (q < s_.size() && s_[q] == ' ') ++q;
        return q < s_.size() && (s_[q] == '_' || s_[q] == '^');
    }

    constexpr int parse_indexed() noexcept {
        Node n{};
        n.kind = Kind::Var;
        if (!parse_name(n.var)) return fail_syntax_i();
        Name repeated{};
        std::size_t at = p_;
        // Scripts in any order and number: x_{i}, x^{i}, A^{i}_{j}, T^{a}{}_{b}{}^{c}.
        for (;;) {
            skip_ws();
            if (at_empty_group_before_script()) {
                p_ = s_.find('}', p_) + 1;
                continue;
            }
            char const m = peek();
            if (m != '_' && m != '^') break;
            if (!parse_subscript(n.idx, /*required=*/true, &repeated, m)) return fail_syntax_i();
        }
        if (repeated.n != 0 && !failed()) {
            eq_.error = Error::RepeatedIndex;
            eq_.error_name = repeated;
            eq_.error_pos = at;
            return -1;
        }
        return new_node(n);
    }
};

// Base names already summed inside the product rooted at `id` (by a contracting
// product or a trace within one variable), for the "at most twice" rule.
[[nodiscard]] constexpr IndexSet contracted_in(Equation const& eq, int id) noexcept {
    Node const& n = eq.nodes[id];
    switch (n.kind) {
        case Kind::Var: return opposite_pairs(n.idx, n.idx);
        case Kind::Neg: return contracted_in(eq, n.a);
        case Kind::Mul: {
            bool ok = true;
            IndexSet r = set_union(n.idx, contracted_in(eq, n.a), ok);
            return set_union(r, contracted_in(eq, n.b), ok);
        }
        default: return IndexSet{};
    }
}

// Set eq.error to HeightMismatch if `a` and `b` hold one index at both heights.
constexpr bool same_heights(Equation& eq, IndexSet const& a, IndexSet const& b) noexcept {
    IndexSet const bad = opposite_pairs(a, b);
    if (bad.n == 0) return true;
    eq.error = Error::HeightMismatch;
    eq.error_name = bad.items[0];
    return false;
}

// Bottom-up index analysis. Returns false and sets eq.error on failure.
constexpr bool analyze_node(Equation& eq, int id) noexcept {
    Node& n = eq.nodes[id];
    bool ok = true;
    switch (n.kind) {
        case Kind::Var: {
            if (n.var == eq.lhs_var) {
                eq.error = Error::LhsVariableOnRhs;
                eq.error_name = n.var;
                return false;
            }
            int slot = eq.var_slot(n.var);
            if (slot < 0) {
                if (eq.nvars >= kMaxVars) {
                    eq.error = Error::Capacity;
                    return false;
                }
                eq.vars[eq.nvars] = n.var;
                eq.var_idx[eq.nvars] = n.idx;
                ++eq.nvars;
            } else if (!eq.var_idx[slot].same_set(n.idx)) {
                eq.error = Error::InconsistentVariable;
                eq.error_name = n.var;
                return false;
            }
            n.free = minus_bases(n.idx, opposite_pairs(n.idx, n.idx));  // A^{i}_{i}: a trace
            return true;
        }
        case Kind::Num:
            n.free = IndexSet{};
            return true;
        case Kind::Neg:
        case Kind::Exp:
        case Kind::Log:
        case Kind::Sqrt:
        case Kind::Tanh:
        case Kind::Sin:
        case Kind::Cos:
        case Kind::Arccos:
            if (!analyze_node(eq, n.a)) return false;
            n.free = eq.nodes[n.a].free;
            return true;
        case Kind::Mul: {
            if (!analyze_node(eq, n.a) || !analyze_node(eq, n.b)) return false;
            IndexSet const& fa = eq.nodes[n.a].free;
            IndexSet const& fb = eq.nodes[n.b].free;
            // An upper and a lower index of one name are summed (Einstein).
            n.idx = opposite_pairs(fa, fb);
            // ... but an index may occur at most twice in one product.
            IndexSet const ca = contracted_in(eq, n.a);
            IndexSet const cb = contracted_in(eq, n.b);
            auto overused = [&](IndexSet const& names, IndexSet const& used) constexpr {
                for (std::size_t i = 0; i < names.n; ++i) {
                    if (used.contains(base_of(names.items[i]))) {
                        eq.error = Error::IndexOverused;
                        eq.error_name = base_of(names.items[i]);
                        return true;
                    }
                }
                return false;
            };
            if (overused(fa, cb) || overused(fb, ca) || overused(n.idx, ca) || overused(n.idx, cb)) return false;
            n.free = minus_bases(set_union(fa, fb, ok), n.idx);
            if (!ok) eq.error = Error::Capacity;
            return ok;
        }
        case Kind::Add:
        case Kind::Sub:
        case Kind::Div:
        case Kind::Lt:
        case Kind::Le:
        case Kind::Gt:
        case Kind::Ge:
            if (!analyze_node(eq, n.a) || !analyze_node(eq, n.b)) return false;
            if (!same_heights(eq, eq.nodes[n.a].free, eq.nodes[n.b].free)) return false;
            n.free = set_union(eq.nodes[n.a].free, eq.nodes[n.b].free, ok);
            if (!ok) eq.error = Error::Capacity;
            return ok;
        case Kind::Call: {
            int const ch[3] = {n.a, n.b, n.c};
            for (int k : ch) {
                if (k >= 0 && !analyze_node(eq, k)) return false;
            }
            Rule const& r = kRules[n.num];
            if (r.sig == Sig::Elementwise) {
                IndexSet f{};
                for (int k : ch) {
                    if (k < 0) continue;
                    if (!same_heights(eq, f, eq.nodes[k].free)) return false;
                    f = set_union(f, eq.nodes[k].free, ok);
                }
                if (!ok) eq.error = Error::Capacity;
                n.free = f;
                return ok;
            }
            // Solve: A has two indices; exactly one of them (the row) is shared with b.
            IndexSet const& A = eq.nodes[n.a].free;
            IndexSet const& b = eq.nodes[n.b].free;
            int shared = 0;
            for (std::size_t i = 0; i < A.n; ++i) shared += b.contains(A.items[i]) ? 1 : 0;
            if (A.n != 2 || shared != 1) {
                eq.error = Error::RuleSignature;
                eq.error_name = n.var;
                return false;
            }
            IndexSet row{};
            for (std::size_t i = 0; i < A.n; ++i) {
                if (b.contains(A.items[i])) row.insert(A.items[i]);
            }
            n.free = set_union(set_minus(A, row), set_minus(b, row), ok);
            if (!ok) eq.error = Error::Capacity;
            return ok;
        }
        case Kind::Sum:
        case Kind::Max:
        case Kind::Min: {
            if (!analyze_node(eq, n.a)) return false;
            IndexSet const& body = eq.nodes[n.a].free;
            // \sum_{k} binds k at whichever height the body has it; record that
            // height so evaluation removes the right axis.
            IndexSet bound{};
            for (std::size_t i = 0; i < n.idx.n; ++i) {
                Name const& k = n.idx.items[i];
                if (body.contains(k)) {
                    bound.insert(k);
                } else if (body.contains(flip(k))) {
                    bound.insert(flip(k));
                } else {
                    eq.error = Error::SumIndexNotInBody;
                    eq.error_name = k;
                    return false;
                }
            }
            n.idx = bound;
            n.free = set_minus(body, n.idx);
            return true;
        }
    }
    return false;
}

}  // namespace detail

// Parse and analyze. constexpr: runs in the compiler (via the literal) or at
// run time (via evaluate_dynamic) with identical results.
[[nodiscard]] constexpr Equation analyze(std::string_view src) noexcept {
    Equation eq = detail::Parser(src).run();
    if (!eq.ok()) return eq;
    if (!detail::analyze_node(eq, eq.root)) return eq;
    IndexSet const& rhs = eq.nodes[eq.root].free;
    if (!rhs.same_set(eq.lhs_idx)) {
        eq.error = Error::LhsRhsMismatch;
        eq.missing = set_minus(eq.lhs_idx, rhs);
        eq.extra = set_minus(rhs, eq.lhs_idx);
        eq.error_name = eq.missing.n ? eq.missing.items[0] : eq.extra.items[0];
    }
    return eq;
}

// The analysed equation of a source string, computed once per string by the
// compiler. Templates below are keyed on the string S, never on the (large)
// Equation value, so it is not copied into template arguments.
template <core::FixedString S>
inline constexpr Equation equation_of = analyze(S.view());

// Human-readable message (used for runtime exceptions and documentation).
[[nodiscard]] inline std::string describe(Equation const& eq) {
    auto list = [](IndexSet const& s) {
        std::string r = "{";
        for (std::size_t i = 0; i < s.n; ++i) {
            if (i) r += ",";
            r += std::string(s.items[i].view());
        }
        return r + "}";
    };
    std::string nm(eq.error_name.view());
    switch (eq.error) {
        case Error::None: return "ok";
        case Error::Syntax: return "syntax error at offset " + std::to_string(eq.error_pos);
        case Error::SumIndexNotInBody: return "\\sum over index '" + nm + "' that does not occur in its body";
        case Error::LhsRhsMismatch:
            return "free indices of the right-hand side do not match the left-hand side: missing " +
                   list(eq.missing) + ", extra " + list(eq.extra);
        case Error::RepeatedIndex: return "index '" + nm + "' repeated within one subscript";
        case Error::InconsistentVariable: return "variable '" + nm + "' used with two different subscript sets";
        case Error::LhsVariableOnRhs: return "left-hand variable '" + nm + "' also occurs on the right-hand side";
        case Error::Capacity: return "equation exceeds the fixed capacity of tensor::tex::ct";
        case Error::RuleSignature:
            return "\\operatorname{" + nm + "}: the arguments do not have the indices the rule needs "
                   "(solve: A with two indices, exactly one shared with b)";
        case Error::HeightMismatch:
            return "index '" + nm + "' is upper on one side and lower on the other of a sum, quotient, "
                   "comparison or rule (only a product sums an upper and a lower index)";
        case Error::IndexOverused: return "index '" + nm + "' occurs more than twice in one product";
        case Error::NumberTooPrecise:
            return "the number at offset " + std::to_string(eq.error_pos) +
                   " has more than six decimal places; only six are kept (write it with six, or as a fraction)";
    }
    return "unknown error";
}

// ─── Compile-time diagnostics ────────────────────────────────────────────
//
// Each error instantiates a class template whose template arguments carry the
// offending name, so the compiler's "required from" note prints it, e.g.
//   error: static assertion failed: tex: \sum over an index that does not occur in its body
//   ... required from 'struct tensor::tex::ct::error::sum_index_not_in_body<tensor::core::FixedString<2>{"k"}>'

namespace error {

template <auto>
inline constexpr bool always_false = false;

template <core::FixedString Index>
struct sum_index_not_in_body {
    static_assert(always_false<Index>, "tex: \\sum over an index that does not occur in its body");
};
template <core::FixedString Missing, core::FixedString Extra>
struct lhs_rhs_index_mismatch {
    static_assert(always_false<Missing>,
                  "tex: free indices of the right-hand side differ from the left-hand side "
                  "(Missing = on LHS but not free on RHS, Extra = free on RHS but not on LHS)");
};
template <core::FixedString Index>
struct repeated_index_in_subscript {
    static_assert(always_false<Index>,
                  "tex: an index is repeated inside one subscript (diagonals are not supported)");
};
template <core::FixedString Variable>
struct variable_with_two_subscript_sets {
    static_assert(always_false<Variable>, "tex: a variable is used with two different subscript sets");
};
template <core::FixedString Variable>
struct lhs_variable_on_rhs {
    static_assert(always_false<Variable>, "tex: the left-hand variable also occurs on the right-hand side");
};
template <std::size_t Offset, core::FixedString Context>
struct syntax_error {
    static_assert(always_false<Offset>,
                  "tex: syntax error (Offset = byte offset, Context = source from that offset)");
};
template <std::size_t Offset, core::FixedString Number>
struct number_more_precise_than_kept {
    static_assert(always_false<Offset>,
                  "tex: a number has more than six decimal places, and only six are kept "
                  "(write it with six, or as a fraction)");
};
template <int Nodes>
struct capacity_exceeded {
    static_assert(always_false<Nodes>, "tex: equation exceeds the fixed capacity (kMaxNodes/kMaxIdx/kMaxName)");
};
template <core::FixedString Variable>
struct unbound_variable {
    static_assert(always_false<Variable>, "tex: equation variable is not bound");
};
template <core::FixedString Name>
struct bound_name_not_in_equation {
    static_assert(always_false<Name>, "tex: bound name does not occur on the right-hand side");
};
template <core::FixedString Name>
struct name_bound_twice {
    static_assert(always_false<Name>, "tex: the same name is bound twice");
};
template <core::FixedString Rule>
struct rule_signature_mismatch {
    static_assert(always_false<Rule>,
                  "tex: a rule's arguments do not have the indices its signature needs "
                  "(solve: A with two indices, exactly one shared with b)");
};
template <core::FixedString Index>
struct index_upper_on_one_side_lower_on_the_other {
    static_assert(always_false<Index>,
                  "tex: an index is upper on one side and lower on the other of a sum, quotient, comparison "
                  "or rule (only a product sums an upper and a lower index)");
};
template <core::FixedString Index>
struct index_occurs_more_than_twice_in_a_product {
    static_assert(always_false<Index>, "tex: an index occurs more than twice in one product");
};
template <core::FixedString Variable, core::FixedString Subscript, core::FixedString TensorLabels>
struct subscript_does_not_match_tensor_labels {
    static_assert(always_false<Variable>,
                  "tex: the variable's subscript set differs from the axis labels of the bound TypedTensor");
};

}  // namespace error

namespace detail {

// Turn a constexpr Name into a FixedString of exactly the right length, so
// generated types compare equal to user-written TypedTensor<T, "b">.
template <auto Str, std::size_t N>
struct FsHolder {
    static constexpr auto value = [] {
        char buf[N + 1]{};
        for (std::size_t i = 0; i < N; ++i) buf[i] = Str.s[i];
        return core::FixedString<N + 1>(buf);
    }();
};
template <Name Nm>
inline constexpr auto fs = FsHolder<Nm, Nm.n>::value;

template <IndexSet S>
[[nodiscard]] constexpr Name join(char sep = ',') {
    Name r{};
    for (std::size_t i = 0; i < S.n; ++i) {
        if (i) r.push(sep);
        for (char c : S.items[i].view()) r.push(c);
    }
    if (r.n == 0) {
        r.push('-');
    }
    return r;
}

template <core::FixedString S>
constexpr void report() {
    constexpr Equation const& E = equation_of<S>;
    if constexpr (E.error == Error::Syntax) {
        constexpr std::string_view v = S.view();
        constexpr Name c = [&] {
            Name r{};
            for (std::size_t i = E.error_pos; i < v.size() && r.n + 1 < 16; ++i) r.push(v[i]);
            if (r.n == 0) r.push('$');
            return r;
        }();
        (void)sizeof(error::syntax_error<E.error_pos, fs<c>>);
    } else if constexpr (E.error == Error::SumIndexNotInBody) {
        (void)sizeof(error::sum_index_not_in_body<fs<E.error_name>>);
    } else if constexpr (E.error == Error::LhsRhsMismatch) {
        (void)sizeof(error::lhs_rhs_index_mismatch<fs<join<E.missing>()>, fs<join<E.extra>()>>);
    } else if constexpr (E.error == Error::RepeatedIndex) {
        (void)sizeof(error::repeated_index_in_subscript<fs<E.error_name>>);
    } else if constexpr (E.error == Error::InconsistentVariable) {
        (void)sizeof(error::variable_with_two_subscript_sets<fs<E.error_name>>);
    } else if constexpr (E.error == Error::LhsVariableOnRhs) {
        (void)sizeof(error::lhs_variable_on_rhs<fs<E.error_name>>);
    } else if constexpr (E.error == Error::Capacity) {
        (void)sizeof(error::capacity_exceeded<E.count>);
    } else if constexpr (E.error == Error::RuleSignature) {
        (void)sizeof(error::rule_signature_mismatch<fs<E.error_name>>);
    } else if constexpr (E.error == Error::HeightMismatch) {
        (void)sizeof(error::index_upper_on_one_side_lower_on_the_other<fs<E.error_name>>);
    } else if constexpr (E.error == Error::IndexOverused) {
        (void)sizeof(error::index_occurs_more_than_twice_in_a_product<fs<E.error_name>>);
    } else if constexpr (E.error == Error::NumberTooPrecise) {
        constexpr std::string_view v = S.view();
        constexpr Name c = [&] {
            Name r{};
            for (std::size_t i = E.error_pos; i < v.size() && r.n + 1 < 16 && (is_digit(v[i]) || v[i] == '.'); ++i)
                r.push(v[i]);
            return r;
        }();
        (void)sizeof(error::number_more_precise_than_kept<E.error_pos, fs<c>>);
    }
}

}  // namespace detail

// ─── Runtime evaluation engine (shared by both binding times) ────────────

namespace detail {

template <class T>
struct NamedArray {
    std::vector<std::string> labels;
    std::vector<std::size_t> extents;
    std::vector<T> data;  // row-major over `labels`

    [[nodiscard]] std::size_t find(std::string_view l) const {
        for (std::size_t i = 0; i < labels.size(); ++i) {
            if (labels[i] == l) return i;
        }
        return labels.size();
    }
};

template <class T>
NamedArray<T> from_dynamic(core::DynamicTensor<T> const& t) {
    NamedArray<T> r;
    for (auto const& ax : t.shape().axes()) {
        r.labels.emplace_back(ax.label);
        r.extents.push_back(ax.extent);
    }
    r.data.assign(t.data(), t.data() + t.size());
    return r;
}

[[nodiscard]] inline std::size_t product(std::vector<std::size_t> const& e) {
    std::size_t p = 1;
    for (auto x : e) p *= x;
    return p;
}

// Iterate over all multi-indices of `extents`, calling f(flat, idx).
template <class F>
void for_each_index(std::vector<std::size_t> const& extents, F&& f) {
    std::size_t total = product(extents);
    std::vector<std::size_t> idx(extents.size(), 0);
    for (std::size_t flat = 0; flat < total; ++flat) {
        f(flat, idx);
        for (std::size_t k = extents.size(); k-- > 0;) {
            if (++idx[k] < extents[k]) break;
            idx[k] = 0;
        }
    }
}

// Iterate over all multi-indices of `extents`, calling f(offsets) where
// offsets[k] = sum_d idx[d] * strides[k][d]. The innermost axis runs as a
// tight loop with constant stride increments, and the outer axes advance the
// offsets incrementally, so the cost per element does not grow with the rank.
template <std::size_t K, class F>
void for_each_strided(std::vector<std::size_t> const& extents,
                      std::array<std::vector<std::size_t>, K> const& strides, F&& f) {
    std::size_t const R = extents.size();
    std::array<std::size_t, K> base{};
    if (R == 0) {
        f(base);
        return;
    }
    if (product(extents) == 0) return;
    std::size_t const inner = extents[R - 1];
    std::array<std::size_t, K> step{};
    for (std::size_t k = 0; k < K; ++k) step[k] = strides[k][R - 1];
    std::vector<std::size_t> idx(R - 1, 0);
    for (;;) {
        std::array<std::size_t, K> off = base;
        for (std::size_t t = 0; t < inner; ++t) {
            f(off);
            for (std::size_t k = 0; k < K; ++k) off[k] += step[k];
        }
        std::size_t d = R - 1;
        bool done = true;
        while (d > 0) {
            --d;
            ++idx[d];
            for (std::size_t k = 0; k < K; ++k) base[k] += strides[k][d];
            if (idx[d] < extents[d]) {
                done = false;
                break;
            }
            for (std::size_t k = 0; k < K; ++k) base[k] -= strides[k][d] * extents[d];
            idx[d] = 0;
        }
        if (done) return;
    }
}

// Work below this many inner iterations stays on one thread. Measured: at 2^15 a
// field-line paper (many contractions of ~10^5 elements per step) ran 66x slower
// than independent processes; thread start-up and spinning dominate small work.
inline constexpr std::size_t kParallelMin = std::size_t{1} << 20;

// for_each_strided split across OpenMP threads along axis 0. The caller puts an
// axis of the RESULT first, so threads write disjoint elements. Without OpenMP
// (no -fopenmp) this is the serial loop.
template <std::size_t K, class F>
void for_each_strided_par(std::vector<std::size_t> const& extents,
                          std::array<std::vector<std::size_t>, K> const& strides, F const& f) {
#ifdef _OPENMP
    std::size_t total = 1;
    for (auto e : extents) total *= e;
    if (!extents.empty() && total >= kParallelMin && extents[0] >= 2) {
        std::size_t const n0 = extents[0];
        int const nt = static_cast<int>(std::min<std::size_t>(static_cast<std::size_t>(omp_get_max_threads()), n0));
        if (nt > 1) {
#pragma omp parallel for schedule(static)
            for (int c = 0; c < nt; ++c) {
                std::size_t const lo = n0 * static_cast<std::size_t>(c) / static_cast<std::size_t>(nt);
                std::size_t const hi = n0 * static_cast<std::size_t>(c + 1) / static_cast<std::size_t>(nt);
                if (lo == hi) continue;
                std::vector<std::size_t> e = extents;
                e[0] = hi - lo;
                std::array<std::size_t, K> off{};
                for (std::size_t k = 0; k < K; ++k) off[k] = strides[k][0] * lo;
                for_each_strided<K>(e, strides, [&](std::array<std::size_t, K> o) {
                    for (std::size_t k = 0; k < K; ++k) o[k] += off[k];
                    f(o);
                });
            }
            return;
        }
    }
#endif
    for_each_strided<K>(extents, strides, f);
}

// Move the largest result axis (a label not in `bound`) to the front, so a
// parallel loop over axis 0 writes disjoint parts of the result.
inline void result_axis_first(std::vector<std::string>& all, std::vector<std::size_t>& ext, IndexSet const& bound) {
    std::size_t best = all.size();
    for (std::size_t i = 0; i < all.size(); ++i) {
        if (bound.contains(make_name(all[i]))) continue;
        if (best == all.size() || ext[i] > ext[best]) best = i;
    }
    if (best == all.size() || best == 0) return;
    std::rotate(all.begin(), all.begin() + static_cast<std::ptrdiff_t>(best), all.begin() + static_cast<std::ptrdiff_t>(best) + 1);
    std::rotate(ext.begin(), ext.begin() + static_cast<std::ptrdiff_t>(best), ext.begin() + static_cast<std::ptrdiff_t>(best) + 1);
}

// Row-major strides of `extents`.
[[nodiscard]] inline std::vector<std::size_t> row_major(std::vector<std::size_t> const& extents) {
    std::vector<std::size_t> s(extents.size(), 1);
    for (std::size_t k = extents.size(); k-- > 1;) s[k - 1] = s[k] * extents[k];
    return s;
}

// Strides of `src` laid out against the axis order of `target` (0 for axes
// src does not have — broadcast).
template <class T>
std::vector<std::size_t> strides_against(NamedArray<T> const& src, std::vector<std::string> const& target) {
    std::vector<std::size_t> own(src.labels.size(), 1);
    for (std::size_t k = src.labels.size(); k-- > 1;) own[k - 1] = own[k] * src.extents[k];
    std::vector<std::size_t> out(target.size(), 0);
    for (std::size_t t = 0; t < target.size(); ++t) {
        std::size_t i = src.find(target[t]);
        if (i != src.labels.size()) out[t] = own[i];
    }
    return out;
}

template <class T, class Op>
NamedArray<T> broadcast_binary(NamedArray<T> const& a, NamedArray<T> const& b, Op op) {
    NamedArray<T> r;
    r.labels = a.labels;
    r.extents = a.extents;
    for (std::size_t j = 0; j < b.labels.size(); ++j) {
        std::size_t i = r.find(b.labels[j]);
        if (i == r.labels.size()) {
            r.labels.push_back(b.labels[j]);
            r.extents.push_back(b.extents[j]);
        } else if (r.extents[i] != b.extents[j]) {
            throw std::invalid_argument("tex: extent mismatch on axis '" + b.labels[j] + "': " +
                                        std::to_string(r.extents[i]) + " vs " +
                                        std::to_string(b.extents[j]));
        }
    }
    auto sa = strides_against(a, r.labels);
    auto sb = strides_against(b, r.labels);
    r.data.resize(product(r.extents));
    T* out = r.data.data();
    T const* pa = a.data.data();
    T const* pb = b.data.data();
    for_each_strided_par<3>(r.extents, {row_major(r.extents), sa, sb},
                            [&](std::array<std::size_t, 3> const& o) { out[o[0]] = op(pa[o[1]], pb[o[2]]); });
    return r;
}

template <class T>
NamedArray<T> permute_to(NamedArray<T> const& a, std::vector<std::string> const& order);

template <class T>
NamedArray<T> sum_over(NamedArray<T> const& a, IndexSet const& bound) {
    NamedArray<T> r;
    for (std::size_t i = 0; i < a.labels.size(); ++i) {
        if (!bound.contains(make_name(a.labels[i]))) {
            r.labels.push_back(a.labels[i]);
            r.extents.push_back(a.extents[i]);
        }
    }
    r.data.assign(product(r.extents), T{});
    auto sr = strides_against(r, a.labels);
    T* out = r.data.data();
    T const* pa = a.data.data();
    for_each_strided<2>(a.extents, {row_major(a.extents), sr},
                        [&](std::array<std::size_t, 2> const& o) { out[o[1]] += pa[o[0]]; });
    return r;
}

// \max / \min over the bound indices.
template <class T, class Pick>
NamedArray<T> extreme_over(NamedArray<T> const& a, IndexSet const& bound, Pick pick) {
    NamedArray<T> r;
    for (std::size_t i = 0; i < a.labels.size(); ++i) {
        if (!bound.contains(make_name(a.labels[i]))) {
            r.labels.push_back(a.labels[i]);
            r.extents.push_back(a.extents[i]);
        }
    }
    r.data.assign(product(r.extents), T{});
    std::vector<char> seen(r.data.size(), 0);
    auto sr = strides_against(r, a.labels);
    T* out = r.data.data();
    T const* pa = a.data.data();
    for_each_strided<2>(a.extents, {row_major(a.extents), sr}, [&](std::array<std::size_t, 2> const& o) {
        T v = pa[o[0]];
        if (!seen[o[1]] || pick(v, out[o[1]])) {
            out[o[1]] = v;
            seen[o[1]] = 1;
        }
    });
    return r;
}

// solve(A, b): A has the row label `row` (shared with b) and the column label `col`.
// The result has b's labels with `row` replaced by `col`: sum_col A x = b per batch.
template <class T>
NamedArray<T> solve_named(NamedArray<T> const& A, NamedArray<T> const& b) {
    if (A.labels.size() != 2) throw std::invalid_argument("tex: solve needs a matrix");
    std::size_t ri = b.find(A.labels[0]) < b.labels.size() ? 0 : 1;
    std::string const row = A.labels[ri], col = A.labels[1 - ri];
    std::size_t const n = A.extents[ri];
    if (A.extents[1 - ri] != n) throw std::invalid_argument("tex: solve needs a square matrix ('" + row + "', '" + col + "')");
    // M[i][j] = A[row = i, col = j]
    std::vector<T> M(n * n);
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t j = 0; j < n; ++j) M[i * n + j] = ri == 0 ? A.data[i * n + j] : A.data[j * n + i];
    // LU with partial pivoting.
    std::vector<std::size_t> piv(n);
    for (std::size_t k = 0; k < n; ++k) {
        std::size_t p = k;
        for (std::size_t i = k + 1; i < n; ++i)
            if (std::abs(M[i * n + k]) > std::abs(M[p * n + k])) p = i;
        if (M[p * n + k] == T{}) throw std::domain_error("tex: solve: the matrix is singular");
        piv[k] = p;
        if (p != k)
            for (std::size_t j = 0; j < n; ++j) std::swap(M[k * n + j], M[p * n + j]);
        for (std::size_t i = k + 1; i < n; ++i) {
            M[i * n + k] /= M[k * n + k];
            for (std::size_t j = k + 1; j < n; ++j) M[i * n + j] -= M[i * n + k] * M[k * n + j];
        }
    }
    // b as (row, batch...).
    std::vector<std::string> order{row};
    for (auto const& l : b.labels)
        if (l != row) order.push_back(l);
    NamedArray<T> bb = permute_to(b, order);
    std::size_t const nb = n ? bb.data.size() / n : 0;
    NamedArray<T> x = bb;
    x.labels[0] = col;
    for (std::size_t c = 0; c < nb; ++c) {
        auto at = [&](std::size_t i) -> T& { return x.data[i * nb + c]; };
        for (std::size_t k = 0; k < n; ++k)
            if (piv[k] != k) std::swap(at(k), at(piv[k]));
        for (std::size_t i = 1; i < n; ++i)
            for (std::size_t j = 0; j < i; ++j) at(i) -= M[i * n + j] * at(j);
        for (std::size_t i = n; i-- > 0;) {
            for (std::size_t j = i + 1; j < n; ++j) at(i) -= M[i * n + j] * at(j);
            at(i) /= M[i * n + i];
        }
    }
    return x;
}

// Complete elliptic integrals K(m), E(m) by the arithmetic-geometric mean (m = k^2 < 1).
template <class T>
std::pair<T, T> ellip_ke(T m) {
    T a = 1, b = std::sqrt(1 - m), s = m / 2, w = T{0.5};
    for (int i = 0; i < 40 && std::abs(a - b) > std::numeric_limits<T>::epsilon() * a; ++i) {
        T const c = (a - b) / 2;
        T const g = std::sqrt(a * b);
        a = (a + b) / 2;
        b = g;
        w *= 2;
        s += w * c * c;
    }
    T const K = static_cast<T>(3.14159265358979323846) / (2 * a);
    return {K, K * (1 - s)};
}

template <class T>
NamedArray<T> permute_to(NamedArray<T> const& a, std::vector<std::string> const& order) {
    NamedArray<T> r;
    r.labels = order;
    for (auto const& l : order) r.extents.push_back(a.extents[a.find(l)]);
    auto sa = strides_against(a, order);
    r.data.resize(product(r.extents));
    T* out = r.data.data();
    T const* pa = a.data.data();
    for_each_strided<2>(r.extents, {row_major(r.extents), sa},
                        [&](std::array<std::size_t, 2> const& o) { out[o[0]] = pa[o[1]]; });
    return r;
}

// Fused \sum over a product of two operands: iterate the union once without
// materialising the outer product (the common contraction case).
template <class T>
NamedArray<T> sum_of_product(NamedArray<T> const& a, NamedArray<T> const& b, IndexSet const& bound) {
    std::vector<std::string> all = a.labels;
    std::vector<std::size_t> ext = a.extents;
    for (std::size_t j = 0; j < b.labels.size(); ++j) {
        std::size_t i = 0;
        for (; i < all.size(); ++i) {
            if (all[i] == b.labels[j]) break;
        }
        if (i == all.size()) {
            all.push_back(b.labels[j]);
            ext.push_back(b.extents[j]);
        } else if (ext[i] != b.extents[j]) {
            throw std::invalid_argument("tex: extent mismatch on axis '" + b.labels[j] + "'");
        }
    }
    NamedArray<T> r;
    for (std::size_t i = 0; i < all.size(); ++i) {
        if (!bound.contains(make_name(all[i]))) {
            r.labels.push_back(all[i]);
            r.extents.push_back(ext[i]);
        }
    }
    r.data.assign(product(r.extents), T{});
    result_axis_first(all, ext, bound);
    auto sa = strides_against(a, all);
    auto sb = strides_against(b, all);
    auto sr = strides_against(r, all);
    T* out = r.data.data();
    T const* pa = a.data.data();
    T const* pb = b.data.data();
    for_each_strided_par<3>(ext, {sr, sa, sb},
                            [&](std::array<std::size_t, 3> const& o) { out[o[0]] += pa[o[1]] * pb[o[2]]; });
    return r;
}

// Fused \sum over a product of any number of factors: iterate the union of
// their axes once, without materialising any partial product.
template <class T>
NamedArray<T> sum_of_factors(std::vector<NamedArray<T>> const& fs, IndexSet const& bound) {
    std::vector<std::string> all;
    std::vector<std::size_t> ext;
    for (auto const& f : fs) {
        for (std::size_t j = 0; j < f.labels.size(); ++j) {
            std::size_t i = 0;
            for (; i < all.size(); ++i) {
                if (all[i] == f.labels[j]) break;
            }
            if (i == all.size()) {
                all.push_back(f.labels[j]);
                ext.push_back(f.extents[j]);
            } else if (ext[i] != f.extents[j]) {
                throw std::invalid_argument("tex: extent mismatch on axis '" + f.labels[j] + "'");
            }
        }
    }
    NamedArray<T> r;
    for (std::size_t i = 0; i < all.size(); ++i) {
        if (!bound.contains(make_name(all[i]))) {
            r.labels.push_back(all[i]);
            r.extents.push_back(ext[i]);
        }
    }
    r.data.assign(product(r.extents), T{});
    result_axis_first(all, ext, bound);
    std::size_t const R = all.size();
    std::size_t const K = fs.size();
    // strides[d][k]: stride of operand k (0 = result) along axis d.
    std::vector<std::size_t> st((K + 1) * R);
    {
        auto sr = strides_against(r, all);
        for (std::size_t d = 0; d < R; ++d) st[d * (K + 1)] = sr[d];
        for (std::size_t k = 0; k < K; ++k) {
            auto sk = strides_against(fs[k], all);
            for (std::size_t d = 0; d < R; ++d) st[d * (K + 1) + k + 1] = sk[d];
        }
    }
    std::vector<T const*> src(K);
    for (std::size_t k = 0; k < K; ++k) src[k] = fs[k].data.data();
    T* out = r.data.data();
    if (product(ext) == 0) return r;
    std::size_t const inner = R ? ext[R - 1] : 1;
    std::size_t const* step = R ? &st[(R - 1) * (K + 1)] : nullptr;
    // One block of axis 0 (rows lo..hi); with R < 2 the whole loop.
    auto run = [&](std::size_t lo, std::size_t hi) {
        std::vector<std::size_t> base(K + 1, 0), off(K + 1), idx(R, 0), e = ext;
        if (R >= 2) {
            e[0] = hi - lo;
            for (std::size_t k = 0; k <= K; ++k) base[k] = st[k] * lo;
        }
        for (;;) {
            off = base;
            for (std::size_t t = 0; t < inner; ++t) {
                T v = src[0][off[1]];
                for (std::size_t k = 1; k < K; ++k) v *= src[k][off[k + 1]];
                out[off[0]] += v;
                if (step) {
                    for (std::size_t k = 0; k <= K; ++k) off[k] += step[k];
                }
            }
            if (R < 2) return;
            std::size_t d = R - 1;
            bool done = true;
            while (d > 0) {
                --d;
                ++idx[d];
                for (std::size_t k = 0; k <= K; ++k) base[k] += st[d * (K + 1) + k];
                if (idx[d] < e[d]) {
                    done = false;
                    break;
                }
                for (std::size_t k = 0; k <= K; ++k) base[k] -= st[d * (K + 1) + k] * e[d];
                idx[d] = 0;
            }
            if (done) return;
        }
    };
#ifdef _OPENMP
    if (R >= 2 && product(ext) >= kParallelMin && ext[0] >= 2 && !bound.contains(make_name(all[0]))) {
        std::size_t const n0 = ext[0];
        int const nt = static_cast<int>(std::min<std::size_t>(static_cast<std::size_t>(omp_get_max_threads()), n0));
#pragma omp parallel for schedule(static)
        for (int c = 0; c < nt; ++c) {
            std::size_t const lo = n0 * static_cast<std::size_t>(c) / static_cast<std::size_t>(nt);
            std::size_t const hi = n0 * static_cast<std::size_t>(c + 1) / static_cast<std::size_t>(nt);
            if (lo < hi) run(lo, hi);
        }
        return r;
    }
#endif
    run(0, R ? ext[0] : 1);
    return r;
}

// Rename the upper axis "^k" of `a` to "k" for each base name k in `bases`
// (so an upper and a lower axis can be matched by name and summed).
template <class T>
void lower_axes(NamedArray<T>& a, IndexSet const& bases) {
    for (auto& l : a.labels) {
        Name const nm = make_name(l);
        if (is_upper(nm) && bases.contains(base_of(nm))) l.erase(0, 1);
    }
}

// The trace of `a` over each base name k in `bases`: sum of the entries
// where the axes "^k" and "k" have the same position (A^{i}_{i}).
template <class T>
NamedArray<T> trace_pairs(NamedArray<T> const& a, IndexSet const& bases) {
    NamedArray<T> cur = a;
    for (std::size_t b = 0; b < bases.n; ++b) {
        std::string const lo(bases.items[b].view());
        std::string const up = "^" + lo;
        std::size_t const iu = cur.find(up), il = cur.find(lo);
        if (cur.extents[iu] != cur.extents[il]) {
            throw std::invalid_argument("tex: trace over '" + lo + "' needs equal extents of '" + up + "' and '" + lo +
                                        "': " + std::to_string(cur.extents[iu]) + " vs " +
                                        std::to_string(cur.extents[il]));
        }
        NamedArray<T> r;
        for (std::size_t i = 0; i < cur.labels.size(); ++i) {
            if (i != iu && i != il) {
                r.labels.push_back(cur.labels[i]);
                r.extents.push_back(cur.extents[i]);
            }
        }
        r.data.assign(product(r.extents), T{});
        auto const own = row_major(cur.extents);
        std::size_t const diag = own[iu] + own[il];
        std::size_t const n = cur.extents[iu];
        // Offset in `cur` of each result element (diagonal position 0).
        std::vector<std::size_t> rs(r.labels.size());
        for (std::size_t k = 0, j = 0; k < cur.labels.size(); ++k) {
            if (k != iu && k != il) rs[j++] = own[k];
        }
        for_each_index(r.extents, [&](std::size_t flat, std::vector<std::size_t> const& idx) {
            std::size_t off = 0;
            for (std::size_t j = 0; j < idx.size(); ++j) off += idx[j] * rs[j];
            T acc{};
            for (std::size_t t = 0; t < n; ++t) acc += cur.data[off + t * diag];
            r.data[flat] = acc;
        });
        cur = std::move(r);
    }
    return cur;
}

template <class T, class Lookup>
NamedArray<T> eval_node(Equation const& eq, int id, Lookup const& lookup);

// Collect the factors of a (possibly nested) product.
template <class T, class Lookup>
void collect_factors(Equation const& eq, int id, Lookup const& lookup, std::vector<NamedArray<T>>& out) {
    Node const& n = eq.nodes[id];
    if (n.kind == Kind::Mul && n.idx.n == 0) {  // a contracting product is evaluated on its own
        collect_factors<T>(eq, n.a, lookup, out);
        collect_factors<T>(eq, n.b, lookup, out);
    } else {
        out.push_back(eval_node<T>(eq, id, lookup));
    }
}

template <class T, class Lookup>
NamedArray<T> eval_node(Equation const& eq, int id, Lookup const& lookup) {
    Node const& n = eq.nodes[id];
    auto unary = [&](auto f) {
        NamedArray<T> x = eval_node<T>(eq, n.a, lookup);
        for (auto& v : x.data) v = f(v);
        return x;
    };
    switch (n.kind) {
        case Kind::Var: {
            IndexSet const tr = opposite_pairs(n.idx, n.idx);
            if (tr.n == 0) return lookup(n.var.view());
            return trace_pairs(lookup(n.var.view()), tr);
        }
        case Kind::Num: {
            NamedArray<T> s;
            s.data = {static_cast<T>(static_cast<double>(n.num) / static_cast<double>(kNumScale))};
            return s;
        }
        case Kind::Neg: return unary([](T v) { return -v; });
        case Kind::Exp: return unary([](T v) { return static_cast<T>(std::exp(v)); });
        case Kind::Log: return unary([](T v) { return static_cast<T>(std::log(v)); });
        case Kind::Sqrt: return unary([](T v) { return static_cast<T>(std::sqrt(v)); });
        case Kind::Tanh: return unary([](T v) { return static_cast<T>(std::tanh(v)); });
        case Kind::Sin: return unary([](T v) { return static_cast<T>(std::sin(v)); });
        case Kind::Cos: return unary([](T v) { return static_cast<T>(std::cos(v)); });
        case Kind::Arccos: return unary([](T v) { return static_cast<T>(std::acos(v)); });
        case Kind::Lt:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x < y ? T{1} : T{0}; });
        case Kind::Le:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x <= y ? T{1} : T{0}; });
        case Kind::Gt:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x > y ? T{1} : T{0}; });
        case Kind::Ge:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x >= y ? T{1} : T{0}; });
        case Kind::Call: {
            std::string_view const fn = kRules[n.num].name;
            if (fn == "solve") return solve_named(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup));
            if (kRules[n.num].arity == 2) {
                auto x = eval_node<T>(eq, n.a, lookup);
                auto y = eval_node<T>(eq, n.b, lookup);
                if (fn == "pow") return broadcast_binary(x, y, [](T u, T v) { return static_cast<T>(std::pow(u, v)); });
                if (fn == "atan2") return broadcast_binary(x, y, [](T u, T v) { return static_cast<T>(std::atan2(u, v)); });
                if (fn == "hypot") return broadcast_binary(x, y, [](T u, T v) { return static_cast<T>(std::hypot(u, v)); });
                if (fn == "max") return broadcast_binary(x, y, [](T u, T v) { return u > v ? u : v; });
                return broadcast_binary(x, y, [](T u, T v) { return u < v ? u : v; });  // min
            }
            if (fn == "abs") return unary([](T v) { return static_cast<T>(std::abs(v)); });
            if (fn == "sign") return unary([](T v) { return v > 0 ? T{1} : (v < 0 ? T{-1} : T{0}); });
            if (fn == "floor") return unary([](T v) { return static_cast<T>(std::floor(v)); });
            if (fn == "ceil") return unary([](T v) { return static_cast<T>(std::ceil(v)); });
            if (fn == "erf") return unary([](T v) { return static_cast<T>(std::erf(v)); });
            if (fn == "K") return unary([](T v) { return ellip_ke(v).first; });
            return unary([](T v) { return ellip_ke(v).second; });  // E
        }
        case Kind::Max: return extreme_over(eval_node<T>(eq, n.a, lookup), n.idx, [](T v, T cur) { return v > cur; });
        case Kind::Min: return extreme_over(eval_node<T>(eq, n.a, lookup), n.idx, [](T v, T cur) { return v < cur; });
        case Kind::Add:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x + y; });
        case Kind::Sub:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x - y; });
        case Kind::Mul: {
            if (n.idx.n == 0) {
                return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                        [](T x, T y) { return x * y; });
            }
            // Einstein: sum over the upper/lower pairs, fused with the product.
            NamedArray<T> x = eval_node<T>(eq, n.a, lookup);
            NamedArray<T> y = eval_node<T>(eq, n.b, lookup);
            lower_axes(x, n.idx);
            lower_axes(y, n.idx);
            return sum_of_product(x, y, n.idx);
        }
        case Kind::Div:
            return broadcast_binary(eval_node<T>(eq, n.a, lookup), eval_node<T>(eq, n.b, lookup),
                                    [](T x, T y) { return x / y; });
        case Kind::Sum: {
            Node const& body = eq.nodes[n.a];
            if (body.kind == Kind::Mul && body.idx.n == 0) {
                std::vector<NamedArray<T>> factors;
                collect_factors<T>(eq, n.a, lookup, factors);
                if (factors.size() == 2) return sum_of_product(factors[0], factors[1], n.idx);
                return sum_of_factors(factors, n.idx);
            }
            return sum_over(eval_node<T>(eq, n.a, lookup), n.idx);
        }
    }
    throw std::logic_error("tex: unreachable node kind");
}

template <class T, class Lookup>
core::DynamicTensor<T> evaluate(Equation const& eq, Lookup const& lookup) {
    NamedArray<T> raw = eval_node<T>(eq, eq.root, lookup);
    std::vector<std::string> order;
    for (std::size_t i = 0; i < eq.lhs_idx.n; ++i) order.emplace_back(eq.lhs_idx.items[i].view());
    NamedArray<T> out = permute_to(raw, order);
    std::vector<core::Axis> axes;
    for (std::size_t i = 0; i < out.labels.size(); ++i) axes.push_back(core::Axis{out.labels[i], out.extents[i]});
    return core::DynamicTensor<T>(core::DynamicShape(std::move(axes)), std::move(out.data));
}

template <class T>
core::DynamicTensor<T> evaluate_env(Equation const& eq,
                                    std::map<std::string, core::DynamicTensor<T>, std::less<>> const& env) {
    auto lookup = [&env](std::string_view nm) { return from_dynamic(env.find(nm)->second); };
    return evaluate<T>(eq, lookup);
}

}  // namespace detail

// ─── Compile-time binding ────────────────────────────────────────────────

template <core::FixedString N, class Tensor>
struct Bound {
    static constexpr auto name = N;
    Tensor const& tensor;
};

template <core::FixedString N, class Tensor>
[[nodiscard]] constexpr Bound<N, Tensor> bind(Tensor const& t) noexcept {
    return {t};
}

namespace detail {

template <class>
struct typed_traits : std::false_type {};
template <class T, core::FixedString... L>
struct typed_traits<core::TypedTensor<T, L...>> : std::true_type {
    using value_type = T;
    [[nodiscard]] static constexpr IndexSet labels() noexcept {
        IndexSet s{};
        (s.insert(make_name(L.view())), ...);
        return s;
    }
};

// Binding checks (C5, C6). Written with helper templates rather than nested
// generic lambdas over parameter packs: GCC 11 ICEs on the latter
// (tsubst_pack_expansion).
template <core::FixedString S, class... B>
struct binding_checker {
    static constexpr Equation const& E = equation_of<S>;
    static constexpr std::size_t N = sizeof...(B);
    static constexpr std::array<std::string_view, N> names{B::name.view()...};

    [[nodiscard]] static constexpr std::size_t count(std::string_view nm) {
        std::size_t c = 0;
        for (auto v : names) c += (v == nm);
        return c;
    }
    [[nodiscard]] static constexpr bool bound(std::string_view nm) { return count(nm) > 0; }

    template <class Bi>
    static constexpr void check_duplicate() {
        if constexpr (count(Bi::name.view()) > 1) (void)sizeof(error::name_bound_twice<Bi::name>);
    }
    template <std::size_t V>
    static constexpr void check_variable_bound() {
        if constexpr (V < E.nvars) {
            if constexpr (!bound(E.vars[V].view())) (void)sizeof(error::unbound_variable<fs<E.vars[V]>>);
        }
    }
    template <class Bi>
    static constexpr void check_labels() {
        constexpr int slot = E.var_slot(make_name(Bi::name.view()));
        if constexpr (slot < 0) {
            (void)sizeof(error::bound_name_not_in_equation<Bi::name>);
        } else {
            using Tn = std::remove_cvref_t<decltype(std::declval<Bi>().tensor)>;
            static_assert(typed_traits<Tn>::value,
                          "tex: compile-time binding requires a TypedTensor (use evaluate_dynamic for DynamicTensor)");
            if constexpr (!E.var_idx[slot].same_set(typed_traits<Tn>::labels())) {
                (void)sizeof(error::subscript_does_not_match_tensor_labels<
                             Bi::name, fs<join<E.var_idx[slot]>()>, fs<join<typed_traits<Tn>::labels()>()>>);
            }
        }
    }
    template <std::size_t... V>
    static constexpr void check_all_variables(std::index_sequence<V...>) {
        (check_variable_bound<V>(), ...);
    }
    static constexpr void run() {
        (check_duplicate<B>(), ...);
        check_all_variables(std::make_index_sequence<kMaxVars>{});
        (check_labels<B>(), ...);
    }
};

template <core::FixedString S, class... B>
constexpr void check_bindings() {
    binding_checker<S, B...>::run();
}

template <class T, core::FixedString S, std::size_t... I>
auto result_type_impl(std::index_sequence<I...>) -> core::TypedTensor<T, fs<equation_of<S>.lhs_idx.items[I]>...>;

template <class T, core::FixedString S>
using result_t = decltype(result_type_impl<T, S>(std::make_index_sequence<equation_of<S>.lhs_idx.n>{}));

}  // namespace detail

// The type of a `_tex` literal. Its template argument is the source text; the
// analysed Equation is a static constexpr member, i.e. part of the type.
template <core::FixedString S>
struct Formula {
    static constexpr Equation const& equation = equation_of<S>;
    static constexpr std::string_view source = S.view();

    // Bind TypedTensors by name and evaluate. Returns TypedTensor<T, LHS...>.
    template <class First, class... Rest>
    auto operator()(First const& first, Rest const&... rest) const {
        constexpr Equation const& E = equation_of<S>;
        detail::check_bindings<S, First, Rest...>();
        using T = typename detail::typed_traits<
            std::remove_cvref_t<decltype(std::declval<First>().tensor)>>::value_type;
        std::map<std::string, core::DynamicTensor<T>, std::less<>> env;
        env.emplace(std::string(First::name.view()), first.tensor.to_dynamic());
        (env.emplace(std::string(Rest::name.view()), rest.tensor.to_dynamic()), ...);
        // Shared by every equation with element type T (not instantiated per S).
        core::DynamicTensor<T> d = detail::evaluate_env<T>(E, env);
        using R = detail::result_t<T, S>;
        return R::from_dynamic(d);
    }
};

namespace literals {

template <core::FixedString S>
consteval auto operator""_tex() {
    if constexpr (!equation_of<S>.ok()) detail::report<S>();
    return Formula<S>{};
}

}  // namespace literals

// ─── Run-time binding (the gradual path) ─────────────────────────────────
//
// Same analyzer, run at run time; binding checks raise std::invalid_argument
// with the same wording as the compile-time diagnostics.
template <class T>
core::DynamicTensor<T> evaluate_dynamic(std::string_view src,
                                        std::map<std::string, core::DynamicTensor<T>, std::less<>> const& env) {
    Equation eq = analyze(src);
    if (!eq.ok()) throw std::invalid_argument("tex: " + describe(eq));
    for (std::size_t v = 0; v < eq.nvars; ++v) {
        auto it = env.find(eq.vars[v].view());
        if (it == env.end()) {
            throw std::invalid_argument("tex: equation variable '" + std::string(eq.vars[v].view()) +
                                        "' is not bound");
        }
        IndexSet have{};
        for (auto const& ax : it->second.shape().axes()) have.insert(make_name(ax.label));
        if (!have.same_set(eq.var_idx[v])) {
            throw std::invalid_argument("tex: subscript set of '" + std::string(eq.vars[v].view()) +
                                        "' differs from the axis labels of the bound tensor");
        }
    }
    for (auto const& [k, _] : env) {
        if (eq.var_slot(make_name(k)) < 0) {
            throw std::invalid_argument("tex: bound name '" + k + "' does not occur on the right-hand side");
        }
    }
    return detail::evaluate_env<T>(eq, env);
}

}  // namespace tensor::tex::ct
