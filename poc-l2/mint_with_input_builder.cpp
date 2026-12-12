// PoC-only builder executable (private regtest, audit commit 51bdf70).
//
// Opens the throwaway regtest wallet created by poc-l2/run_poc_l2.py,
// builds ONE mint_token transaction that also spends a ZY input of exactly
// the declared amount (see wallet2_mint_with_input.cpp), relays it via
// wallet2::commit_tx, and prints the tx hash for the harness.
//
// Usage:
//   beldex-poc-mint-with-input --wallet <path> --daemon <url>
//       --token-id <hex> --amount <atomic units>
//
// No mainnet, no public testnet, no real BDX, no user wallet/seed: the
// wallet is the harness's throwaway regtest wallet and the network type is
// hard-coded to FAKECHAIN.
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

#include "common/fs.h"
#include "common/hex.h"
#include "cryptonote_basic/cryptonote_format_utils.h"
#include "cryptonote_basic/tx_extra.h"
#include "cryptonote_config.h"
#include "wallet/wallet2.h"

namespace
{
std::string arg_value(int argc, char** argv, const std::string& name)
{
  for (int i = 1; i + 1 < argc; ++i)
    if (name == argv[i])
      return argv[i + 1];
  return {};
}
} // namespace

int main(int argc, char** argv)
{
  const std::string wallet_path = arg_value(argc, argv, "--wallet");
  const std::string daemon = arg_value(argc, argv, "--daemon");
  const std::string token_hex = arg_value(argc, argv, "--token-id");
  const std::string amount_str = arg_value(argc, argv, "--amount");
  if (wallet_path.empty() || daemon.empty() || token_hex.empty() || amount_str.empty())
  {
    std::cerr << "usage: beldex-poc-mint-with-input --wallet <path> "
                 "--daemon <url> --token-id <hex> --amount <n>\n";
    return 64;
  }

  crypto::token_id token_id;
  if (!tools::hex_to_type(token_hex, token_id) || token_id == crypto::null_tid)
  {
    std::cerr << "POC_BUILDER_ERROR: bad token_id\n";
    return 64;
  }
  const uint64_t amount = std::stoull(amount_str);

  try
  {
    tools::wallet2 wallet(cryptonote::network_type::FAKECHAIN,
                          /*kdf_rounds=*/1, /*unattended=*/true);
    wallet.init(daemon, std::nullopt, "", 0, /*trusted_daemon=*/true);
    wallet.load(fs::path(wallet_path), epee::wipeable_string(""));
    wallet.refresh(/*trusted_daemon=*/true);

    // TDO exactly as the stock wallet RPC mint_token builds it.
    cryptonote::tx_extra_token_descriptor_operation tdo{};
    tdo.operation_type = cryptonote::token_descriptor_operation_type::mint_token;
    tdo.fields = static_cast<uint8_t>(cryptonote::token_field_token_id
                                      | cryptonote::token_field_amount);
    tdo.token_id = token_id;
    tdo.amount = amount;
    std::vector<uint8_t> extra;
    if (!cryptonote::add_token_descriptor_operation_to_tx_extra(extra, tdo))
    {
      std::cerr << "POC_BUILDER_ERROR: cannot encode TDO\n";
      return 1;
    }

    auto ptx = wallet.create_token_mint_with_input_tx_poc(
        token_id, amount, cryptonote::TX_OUTPUT_DECOYS,
        tools::wallet2::tx_priority_unimportant, extra,
        /*subaddr_account=*/0);

    const std::string tx_hash =
        tools::type_to_hex(cryptonote::get_transaction_hash(ptx.tx));
    std::cout << "POC_TX_HASH=" << tx_hash << "\n";
    std::cout << "POC_TX_FEE=" << ptx.fee << "\n";
    std::cout.flush();

    wallet.commit_tx(ptx);
    wallet.store();
    std::cout << "POC_TX_RELAYED=" << tx_hash << "\n";
    return 0;
  }
  catch (const std::exception& e)
  {
    std::cerr << "POC_BUILDER_ERROR: " << e.what() << "\n";
    return 1;
  }
}
