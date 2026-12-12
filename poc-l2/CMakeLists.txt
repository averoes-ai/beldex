# PoC-only builder executable (private regtest, audit commit 51bdf70).
# Not part of the stock build: this directory is added from the root
# CMakeLists.txt solely so CI can build beldex-poc-mint-with-input.
# wallet2_mint_with_input.cpp defines a wallet2 member declared in
# src/wallet/wallet2.h; it is compiled only into this executable, never
# into the wallet library, so stock wallet binaries are unchanged.
beldex_add_executable(poc_mint_with_input "beldex-poc-mint-with-input"
  mint_with_input_builder.cpp
  wallet2_mint_with_input.cpp
  )

target_link_libraries(poc_mint_with_input
  PRIVATE
    wallet
    extra)
