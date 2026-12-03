find_package(doctest CONFIG REQUIRED)

add_executable(tensor_tests
    test_version.cpp
    test_axis_shape.cpp
    test_tensor.cpp
    test_format.cpp
    test_mdspan_interop.cpp
    test_dynamic_tensor.cpp
    test_broadcast.cpp
    test_ops.cpp
    test_tex_parser.cpp
    test_function_reference_tensors.cpp
    test_autograd.cpp
    test_autograd_activations.cpp
    test_autograd_broadcast.cpp
    test_contract.cpp
    test_autograd_dot.cpp
    test_reference_backend.cpp
    test_eigen_backend.cpp
    test_webgpu_backend.cpp
    test_webgpu_wgsl.cpp
    test_label_tag.cpp
    test_typed_tensor.cpp
    test_tex_evaluate.cpp
    test_autograd_zero_grad_sgd.cpp
    test_autograd_trig_sqrt.cpp
    test_autograd_div.cpp
    test_autograd_reduce.cpp
    test_tex_static.cpp
    test_tex_program.cpp
)

target_link_libraries(tensor_tests
    PRIVATE
        tensor::tensor
        doctest::doctest
)

# Standard portable warning set; project-wide CMake helper would normalize
# these per compiler, but a single tests/ target is small enough to inline.
#
# `-Wno-unused-result` (and MSVC `/wd4834`) is intentional: doctest's
# CHECK_THROWS_AS macro discards the value of the expression by design,
# which collides with the `[[nodiscard]]` attributes on the public API.
# The attribute is correct for production callers; suppressing the warning
# in tests preserves both the production discipline and the test idiom.
if(MSVC)
    target_compile_options(tensor_tests PRIVATE /W4 /wd4834)
    if(TENSOR_WARNINGS_AS_ERRORS)
        target_compile_options(tensor_tests PRIVATE /WX)
    endif()
else()
    target_compile_options(tensor_tests
        PRIVATE -Wall -Wextra -Wpedantic -Wno-unused-result)
    if(TENSOR_WARNINGS_AS_ERRORS)
        target_compile_options(tensor_tests PRIVATE -Werror)
    endif()
endif()

include(doctest)
doctest_discover_tests(tensor_tests)

# Compile-time rejections of tensor::tex::ct: each file must fail to compile
# with the diagnostic named on its "// EXPECT:" line (00_control must compile).
# The driver invokes the compiler with GCC/Clang flags (-std=c++20
# -fsyntax-only), so these tests are registered for those compilers only.
file(GLOB TENSOR_COMPILE_FAIL_SOURCES CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/compile_fail/*.cpp")
if(NOT CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    set(TENSOR_COMPILE_FAIL_SOURCES "")
endif()
foreach(src IN LISTS TENSOR_COMPILE_FAIL_SOURCES)
    get_filename_component(name "${src}" NAME_WE)
    add_test(NAME "compile_fail.${name}"
             COMMAND "${CMAKE_COMMAND}"
                     "-DCXX=${CMAKE_CXX_COMPILER}"
                     "-DINC=${PROJECT_SOURCE_DIR}/include"
                     "-DSRC=${src}"
                     -P "${CMAKE_CURRENT_SOURCE_DIR}/compile_fail/check.cmake")
endforeach()
