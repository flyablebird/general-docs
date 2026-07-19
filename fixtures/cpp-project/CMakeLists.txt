cmake_minimum_required(VERSION 3.20)
project(general_docs_cpp_fixture LANGUAGES CXX)

add_library(answer src/answer.cpp)
target_include_directories(answer PUBLIC include)
target_compile_features(answer PUBLIC cxx_std_20)

