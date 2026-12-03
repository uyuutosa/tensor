#include <tensor/tex/static.hpp>
using namespace tensor::tex::ct::literals;
using tensor::core::TypedTensor;
using tensor::tex::ct::bind;
// EXPECT-COMPILES
int main() {
  TypedTensor<double,"batch","head","query","dim"> q{{1,1,1,1},{1}};
  TypedTensor<double,"head","batch","dim","key"> k{{1,1,1,1},{1}};   // different storage order
  TypedTensor<double,"batch","head","query","key"> s =
      R"(s_{batch,head,query,key} = \sum_{\mathsf{dim}} q_{batch,head,query,dim} k_{batch,head,key,dim})"_tex(bind<"q">(q), bind<"k">(k));
  (void)s;
}
