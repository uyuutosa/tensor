# Compile one file with -fsyntax-only and assert the outcome.
#   // EXPECT: <substring>   -> compilation must FAIL and stderr must contain <substring>
#   // EXPECT-COMPILES       -> compilation must SUCCEED
# Invoked as: cmake -DCXX=... -DINC=... -DSRC=... -P check.cmake
file(READ "${SRC}" body)
execute_process(
    COMMAND "${CXX}" -std=c++20 -fsyntax-only "-I${INC}" "${SRC}"
    RESULT_VARIABLE rc ERROR_VARIABLE err OUTPUT_VARIABLE out)
if(body MATCHES "// EXPECT-COMPILES")
    if(NOT rc EQUAL 0)
        message(FATAL_ERROR "expected ${SRC} to compile, but it failed:\n${err}")
    endif()
    return()
endif()
string(REGEX MATCH "// EXPECT: ([^\n]*)" _ "${body}")
set(expect "${CMAKE_MATCH_1}")
if(expect STREQUAL "")
    message(FATAL_ERROR "${SRC}: no '// EXPECT:' line")
endif()
if(rc EQUAL 0)
    message(FATAL_ERROR "expected ${SRC} to FAIL to compile, but it compiled")
endif()
string(FIND "${err}" "${expect}" pos)
if(pos EQUAL -1)
    message(FATAL_ERROR "${SRC} failed to compile, but without the expected diagnostic '${expect}':\n${err}")
endif()
message(STATUS "ok: ${SRC} -> '${expect}'")
