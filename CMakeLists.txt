# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.18)
project(soft_program_app LANGUAGES C VERSION 0.1.0)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)   # POSIX shm/sem and clock_nanosleep

option(SOFTPLC_WITH_EIP     "Build the EtherNet/IP Adapter (target) protocol adapter" ON)
option(SOFTPLC_WITH_OPENER  "Link the real OpENer stack into the EtherNet/IP adapter" OFF)
option(SOFTPLC_WITH_EIP_SCANNER "Build the EtherNet/IP Scanner (originator) adapter" ON)
option(SOFTPLC_WITH_EIPSCANNER  "Link the real EIPScanner stack into the Scanner adapter" OFF)
option(SOFTPLC_BUILD_TESTS  "Build the test suite" ON)
option(SOFTPLC_WERROR       "Treat warnings as errors" OFF)

# OpENer rounds a requested RPI up to a multiple of its timer tick, so this is
# a hard floor on the Adapter's production rate. 10 ms serves every RPI this
# project recommends; 1 ms is needed for sub-10 ms and costs ~2.3 points of CPU
# in the adapter process. See docs/eip-rpi-evaluation.md.
set(SOFTPLC_OPENER_TICK_MS 10 CACHE STRING
    "OpENer timer resolution in ms; also the Adapter's minimum RPI")

# Where the PLC program comes from: every *.c directly in this directory is
# built into `softplc`, and one of them defines softplc_register_programs()
# (include/softplc/user_program.h).
set(SOFTPLC_PROGRAM_DIR "${CMAKE_CURRENT_SOURCE_DIR}/examples" CACHE PATH
    "Directory with the PLC program's C sources")

add_compile_options(
  -Wall -Wextra -Wpedantic
  -Wshadow -Wcast-qual
  -Wvla -Wpointer-arith
  # Prototype warnings are C-only; applying them to the scanner's C++ backend
  # would just emit "not valid for C++" on every compile.
  $<$<COMPILE_LANGUAGE:C>:-Wmissing-prototypes>
  $<$<COMPILE_LANGUAGE:C>:-Wstrict-prototypes>
)
if(SOFTPLC_WERROR)
  add_compile_options(-Werror)
endif()

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "" FORCE)
endif()

find_package(Threads REQUIRED)

# --------------------------------------------------------------------------
# softplc_core - the IEC 61131-3 runtime and the adapter abstraction.
# Nothing protocol-specific may be linked in here.
# --------------------------------------------------------------------------
add_library(softplc_core STATIC
  src/core/plc_types.c
  src/core/plc_config.c
  src/core/plc_log.c
  src/core/process_image.c
  src/core/std_fb.c
  src/core/protocol_adapter.c
  src/core/adapter_registry.c
  src/core/plc_runtime.c
  src/core/plc_diag.c
  src/ipc/spsc_ring.c
  src/ipc/shm.c
  src/trace/trace_writer.c
)
target_include_directories(softplc_core PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/include
  ${CMAKE_CURRENT_SOURCE_DIR}/src/trace
)
target_link_libraries(softplc_core PUBLIC Threads::Threads rt)
target_compile_definitions(softplc_core PUBLIC
  SOFTPLC_WITH_EIP=$<BOOL:${SOFTPLC_WITH_EIP}>
  SOFTPLC_WITH_EIP_SCANNER=$<BOOL:${SOFTPLC_WITH_EIP_SCANNER}>
)

# --------------------------------------------------------------------------
# softplc_trace_reader - the other side of the scan trace.
#
# Kept out of softplc_core so the PLC itself cannot come to depend on reading
# its own record. It links the core for the region's name and the configuration.
# --------------------------------------------------------------------------
add_library(softplc_trace_reader STATIC
  src/trace/trace_reader.c
  src/trace/json_out.c
)
target_include_directories(softplc_trace_reader PUBLIC
  ${CMAKE_CURRENT_SOURCE_DIR}/src/trace
)
target_link_libraries(softplc_trace_reader PUBLIC softplc_core)

# --------------------------------------------------------------------------
# softplc_adapters - the pluggable protocol layer.
#
# Split from softplc_core so the core has no link-time dependency on any
# protocol.  The EtherNet/IP adapter contributes only its PLC-side proxy here;
# the stack itself lives in a separate executable, and that split is the
# crash-containment boundary.
# --------------------------------------------------------------------------
add_library(softplc_adapters STATIC
  src/adapters/builtins.c
  src/adapters/loopback/loopback_adapter.c
)
target_link_libraries(softplc_adapters PUBLIC softplc_core)

if(SOFTPLC_WITH_EIP)
  target_sources(softplc_adapters PRIVATE
    src/adapters/eip/eip_adapter_proxy.c
    src/adapters/eip/eip_names.c
  )
  target_include_directories(softplc_adapters PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/eip
  )
endif()

if(SOFTPLC_WITH_EIP_SCANNER)
  target_sources(softplc_adapters PRIVATE
    src/adapters/eip_scanner/eip_scanner_proxy.c
    src/adapters/eip_scanner/eip_scanner_names.c
    src/adapters/eip_scanner/eip_scanner_config.c
  )
  target_include_directories(softplc_adapters PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/eip_scanner
  )
endif()

# The factories are referenced only from builtins.c, and builtins.c only by
# name from an executable, so plain static linking would let the linker drop
# the objects that define them.
set(SOFTPLC_ADAPTERS_LINK
  -Wl,--whole-archive softplc_adapters -Wl,--no-whole-archive softplc_core)

# --------------------------------------------------------------------------
# PLC core executable
# --------------------------------------------------------------------------
file(GLOB SOFTPLC_PROGRAM_SRC CONFIGURE_DEPENDS "${SOFTPLC_PROGRAM_DIR}/*.c")
if(NOT SOFTPLC_PROGRAM_SRC)
  message(FATAL_ERROR
    "SOFTPLC_PROGRAM_DIR has no *.c files: '${SOFTPLC_PROGRAM_DIR}'. "
    "Point it at the directory that holds your PLC program.")
endif()

# Everything of `softplc` but the program. Absolute, because the tests build the
# same executable around a program of their own.
set(SOFTPLC_APP_SRC
  ${CMAKE_CURRENT_SOURCE_DIR}/src/app/softplc_main.c
  ${CMAKE_CURRENT_SOURCE_DIR}/src/app/softplc_status.c
  ${CMAKE_CURRENT_SOURCE_DIR}/src/app/softplc_trace.c
)
add_executable(softplc ${SOFTPLC_APP_SRC} ${SOFTPLC_PROGRAM_SRC})
# The program directory is deliberately not an include path: a program finds its
# own headers beside its sources, and a "signal.h" or "time.h" there must not
# shadow the system header the core includes. libm is for the program.
target_link_libraries(softplc PRIVATE ${SOFTPLC_ADAPTERS_LINK} m)

# --------------------------------------------------------------------------
# softplc-watch - the trace of a running PLC as JSON lines.
#
# Not an option of `softplc`, which ignores arguments it does not know: asking
# an older one for this would start a second PLC.
# --------------------------------------------------------------------------
add_executable(softplc-watch src/app/softplc_watch.c)
target_link_libraries(softplc-watch PRIVATE softplc_trace_reader softplc_core)

# --------------------------------------------------------------------------
# EtherNet/IP adapter process
# --------------------------------------------------------------------------
if(SOFTPLC_WITH_EIP)
  if(SOFTPLC_WITH_OPENER)
    include(cmake/OpENer.cmake)
    set(EIP_BACKEND_SRC src/adapters/eip/eip_backend_opener.c)
  else()
    set(EIP_BACKEND_SRC src/adapters/eip/eip_backend_loopback.c)
  endif()

  add_executable(softplc-eip-adapter
    src/adapters/eip/eip_adapter_main.c
    src/adapters/eip/eip_names.c
    ${EIP_BACKEND_SRC}
  )
  target_include_directories(softplc-eip-adapter PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/eip
  )
  target_link_libraries(softplc-eip-adapter PRIVATE softplc_core)

  if(SOFTPLC_WITH_OPENER)
    target_link_libraries(softplc-eip-adapter PRIVATE opener)
    target_compile_definitions(softplc-eip-adapter PRIVATE
      SOFTPLC_WITH_OPENER=1
      SOFTPLC_OPENER_TICK_MS=${SOFTPLC_OPENER_TICK_MS})
    # The backend includes OpENer's headers, which predate some of the
    # warnings this project enables.  Relax only the ones upstream trips, and
    # only for the file that includes them.
    set_source_files_properties(src/adapters/eip/eip_backend_opener.c
      PROPERTIES COMPILE_OPTIONS "-Wno-strict-prototypes")
  endif()
endif()

# --------------------------------------------------------------------------
# EtherNet/IP Scanner process
#
# Its service loop is C, not C++, even though the stack is C++20: that file
# owns the _Atomic rings, and keeping it in C means the two languages never
# have to agree on an atomic's layout. Only the backend TU is C++.
# --------------------------------------------------------------------------
if(SOFTPLC_WITH_EIP_SCANNER)
  enable_language(CXX)
  set(CMAKE_CXX_STANDARD 20)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)

  if(SOFTPLC_WITH_EIPSCANNER)
    include(cmake/EIPScanner.cmake)
    set(SCANNER_BACKEND_SRC src/adapters/eip_scanner/eip_scanner_backend_eipscanner.cpp)
  else()
    set(SCANNER_BACKEND_SRC src/adapters/eip_scanner/eip_scanner_backend_mirror.cpp)
  endif()

  add_executable(softplc-eip-scanner
    src/adapters/eip_scanner/eip_scanner_main.c
    src/adapters/eip_scanner/eip_scanner_names.c
    src/adapters/eip_scanner/eip_scanner_config.c
    ${SCANNER_BACKEND_SRC}
  )
  target_include_directories(softplc-eip-scanner PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/eip_scanner
  )
  target_link_libraries(softplc-eip-scanner PRIVATE softplc_core)

  if(SOFTPLC_WITH_EIPSCANNER)
    target_link_libraries(softplc-eip-scanner PRIVATE EIPScannerS)
    target_compile_definitions(softplc-eip-scanner PRIVATE SOFTPLC_WITH_EIPSCANNER=1)
    # The backend includes upstream headers; relax only what they trip, and
    # only for that file.
    set_source_files_properties(${SCANNER_BACKEND_SRC}
      PROPERTIES COMPILE_OPTIONS "-Wno-shadow;-Wno-cast-qual")
  endif()
endif()

# --------------------------------------------------------------------------
# Phase 0 measurement harness. Not part of the shipped image; built with the
# tests so it cannot rot.
#
# NOTE: adding a new top-level source directory here means adding it to the
# COPY list in every docker/Dockerfile.* that configures with the option
# guarding it. Missing that fails the image build and nothing else, so it is
# invisible until CI's `images` job runs. This has now caught `tools/` once and
# `patches/` once; the second time the note was already here.
# --------------------------------------------------------------------------
if(SOFTPLC_BUILD_TESTS AND SOFTPLC_WITH_EIP)
  add_executable(bench_exchange tools/bench_exchange.c)
  target_link_libraries(bench_exchange PRIVATE ${SOFTPLC_ADAPTERS_LINK})
  add_dependencies(bench_exchange softplc-eip-adapter)

  # Two of these, run against each other in separate network namespaces, are
  # what verifies real EtherNet/IP traffic between two soft PLCs.
  if(SOFTPLC_WITH_EIP_SCANNER)
    add_executable(e2e_two_plc tools/e2e_two_plc.c)
    target_link_libraries(e2e_two_plc PRIVATE ${SOFTPLC_ADAPTERS_LINK})

    # Failsafe content across a real CIP connection loss, which the suite
    # cannot reach: there the peer is killed, here it stays alive and only
    # the connection under it goes.
    add_executable(e2e_cip_failsafe tools/e2e_cip_failsafe.c)
    target_link_libraries(e2e_cip_failsafe PRIVATE ${SOFTPLC_ADAPTERS_LINK})

    # A cable pull, which iptables cannot reproduce: dropping UDP 2222 leaves
    # the TCP session up, so session re-registration and a fresh ForwardOpen
    # never run. This watches the image across a real link down and back up.
    add_executable(e2e_link_survive tools/e2e_link_survive.c)
    target_link_libraries(e2e_link_survive PRIVATE ${SOFTPLC_ADAPTERS_LINK})
  endif()


  # The wire itself, when the kernel cannot be the wire. netem is absent here
  # (CONFIG_NET_SCH_NETEM unset), so delay, jitter and reordering are injected
  # by forwarding frames in userspace between two namespaces.
  # Malformed input aimed at the class 1 I/O port, which is a UDP port anyone
  # on the plant network can reach.
  add_executable(cip_fuzz tools/cip_fuzz.c)

  add_executable(cip_impair tools/cip_impair.c)
  target_link_libraries(cip_impair PRIVATE Threads::Threads)
  # Wire-level measurement. Links nothing from this project on purpose: it has
  # to be able to contradict the processes it is watching, so it shares no code
  # with them and reads only what left the interface.
  add_executable(eip_probe tools/eip_probe.c)
  target_link_libraries(eip_probe PRIVATE m)
endif()

# What recording a scan costs. Needs no protocol, so unlike the harness above
# it does not depend on one.
if(SOFTPLC_BUILD_TESTS)
  add_executable(bench_trace tools/bench_trace.c)
  target_link_libraries(bench_trace PRIVATE softplc_core)
endif()

# --------------------------------------------------------------------------
if(SOFTPLC_BUILD_TESTS)
  enable_testing()
  add_subdirectory(tests)
endif()

message(STATUS "soft-program-app ${PROJECT_VERSION}")
message(STATUS "  EtherNet/IP adapter : ${SOFTPLC_WITH_EIP}")
message(STATUS "  OpENer stack linked : ${SOFTPLC_WITH_OPENER}")
message(STATUS "  OpENer timer tick   : ${SOFTPLC_OPENER_TICK_MS} ms (Adapter min RPI)")
message(STATUS "  EtherNet/IP scanner : ${SOFTPLC_WITH_EIP_SCANNER}")
message(STATUS "  EIPScanner linked   : ${SOFTPLC_WITH_EIPSCANNER}")
message(STATUS "  tests               : ${SOFTPLC_BUILD_TESTS}")
