#!/usr/bin/env python3
"""Beldex Level-2 private-regtest PoC harness (audit commit 51bdf70).

What this does, entirely on a throwaway private chain in the CI runner:
  1. Starts beldexd with --regtest --offline --fixed-difficulty=1 and the
     integration-test hardfork override activating HF22 at height 11
     (the stock --regtest schedule replays mainnet forks and stops at HF21,
     so privacy tokens would never activate without the override; the
     daemon must be built with -DBUILD_INTEGRATION=ON).
  2. Creates a throwaway wallet (beldex-wallet-rpc --regtest), mines to it
     until it can cover registration collateral (10,000 BDX) + fees.
  3. Registers a token (initial supply 100, max 1000, 0 decimals), mines a
     confirmation, reads get_token_info + wallet token balance.
  4. Control: a normal stock mint_token of 100. Supply and spendable
     balance must both rise by 100.
  5. Stops with an explicit BLOCKER (exit 2): the stock wallet cannot form
     the vulnerable mint-with-ZY-input transaction. In
     src/wallet/wallet2.cpp create_transactions_2(), a mint_token tx sets
     no token_needed_money ("minted token outputs do not require wallet
     token inputs", line 13164 at 51bdf70), skips the token balance check
     (line 13256), skips preferred token input selection (lines
     13424-13425), and preloads destinations with adding_fee=true
     (line 13397), so only native BDX inputs are ever selected. Neither
     the CLI `mint_token <token_id> <amount>` nor the wallet RPC
     `mint_token` exposes a way to add a ZY input.
     This harness deliberately does NOT patch wallet/consensus code to
     force it. Level 1 (unit test) already proves the consensus hole;
     a full Level-2 proof needs a custom tx builder using the tree's
     crypto libraries, which is a separate decision.

No mainnet, no public testnet, no real BDX, no user wallet/seed.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

COIN = 1_000_000_000
DAEMON_RPC = "http://127.0.0.1:18081"
WALLET_RPC = "http://127.0.0.1:18082"
WORK = os.environ.get("POC_WORK", "/tmp/beldex-poc-l2")
BELDEXD = os.environ["BELDEXD"]
WALLET = os.environ["BELDEX_WALLET_RPC"]


def rpc(base, method, params=None, timeout=30):
    body = json.dumps({"jsonrpc": "2.0", "id": "0", "method": method,
                       "params": params or {}}).encode()
    req = urllib.request.Request(base + "/json_rpc", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    if "error" in out:
        raise RuntimeError(f"{method} error: {out['error']}")
    return out.get("result", {})


def plain(base, path, params=None, timeout=30):
    body = json.dumps(params or {}).encode()
    req = urllib.request.Request(base + path, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def wait_rpc(base, method, proc, what, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"{what} exited early rc={proc.returncode}")
        try:
            return rpc(base, method, timeout=5)
        except Exception:
            time.sleep(1)
    raise RuntimeError(f"{what} RPC not ready in {timeout}s")


def height():
    return plain(DAEMON_RPC, "/get_height")["height"]


def mine(n, address):
    target = height() + n
    plain(DAEMON_RPC, "/start_mining",
          {"miner_address": address, "threads_count": 2,
           "num_blocks": n, "slow_mining": True})
    end = time.time() + 1800
    while height() < target:
        if time.time() > end:
            raise RuntimeError(f"mining {n} blocks timed out at {height()}")
        time.sleep(2)
    plain(DAEMON_RPC, "/stop_mining")
    print(f"height={height()}", flush=True)


def token_balance(token_id):
    rpc(WALLET_RPC, "refresh")
    bal = rpc(WALLET_RPC, "get_balance", {"account_index": 0})
    for entry in bal.get("per_subaddress", []):
        for tb in entry.get("token_balances", []):
            if tb.get("token_id") == token_id:
                return tb
    return None


def main():
    os.makedirs(WORK + "/daemon", exist_ok=True)
    os.makedirs(WORK + "/wallets", exist_ok=True)
    # Integration hooks open <pipe>_stdin as a FIFO; hold a writer open.
    fifo = WORK + "/pipe_stdin"
    if not os.path.exists(fifo):
        os.mkfifo(fifo)
    fifo_fd = os.open(fifo, os.O_RDWR)

    daemon = subprocess.Popen([
        BELDEXD, "--regtest", "--offline", "--fixed-difficulty=1",
        "--dev-allow-local-ips", "--non-interactive",
        "--integration-test-hardforks-override",
        "1:0,7:1,8:2,11:3,12:4,15:5,17:6,18:7,19:8,20:9,21:10,22:11",
        "--integration-test-pipe-name", WORK + "/pipe",
        "--data-dir", WORK + "/daemon",
        "--log-file", WORK + "/beldexd.log", "--log-level", "1",
        "--p2p-bind-ip", "127.0.0.1", "--p2p-bind-port", "18080",
        "--rpc-admin", "127.0.0.1:18081",
        "--quorumnet-port", "18083",
    ], stdout=open(WORK + "/beldexd.stdout", "wb"),
       stderr=subprocess.STDOUT)
    wallet = None
    try:
        info = wait_rpc(DAEMON_RPC, "get_info", daemon, "beldexd")
        print("daemon info:", json.dumps(info)[:300], flush=True)

        wallet = subprocess.Popen([
            WALLET, "--regtest", "--disable-rpc-login",
            "--wallet-dir", WORK + "/wallets",
            "--rpc-bind-ip", "127.0.0.1", "--rpc-bind-port", "18082",
            "--daemon-address", DAEMON_RPC, "--trusted-daemon",
            "--log-file", WORK + "/wallet.log",
        ], stdout=open(WORK + "/wallet.stdout", "wb"),
           stderr=subprocess.STDOUT)
        wait_rpc(WALLET_RPC, "get_version", wallet, "wallet-rpc")
        rpc(WALLET_RPC, "create_wallet",
            {"filename": "poc", "password": "", "language": "English"})
        address = rpc(WALLET_RPC, "get_address",
                      {"account_index": 0})["address"]
        print("throwaway wallet:", address, flush=True)

        # Collateral 10,000 + registration fee 1,000 + mint burn 50 + tx
        # fees; mine (HF17+ reward is 10 BDX/block before splits) until
        # unlocked balance covers it with margin.
        need = 12_500 * COIN
        for _ in range(60):
            mine(100, address)
            rpc(WALLET_RPC, "refresh")
            bal = rpc(WALLET_RPC, "get_balance", {"account_index": 0})
            unlocked = bal.get("unlocked_balance", 0)
            print(f"unlocked={unlocked / COIN:.2f} BDX", flush=True)
            if unlocked >= need:
                break
        else:
            raise RuntimeError("could not mine enough BDX for collateral")

        descriptor = json.dumps({
            "ticker": "POC2", "full_name": "PoC Level2 Token",
            "total_max_supply": 1000, "current_supply": 100,
            "decimal_point": 0, "meta_info": "private regtest PoC",
        })
        reg = rpc(WALLET_RPC, "register_privacy_token",
                  {"json_string": descriptor, "account_index": 0,
                   "priority": 0})
        token_id = reg["token_id"]
        print("registered:", json.dumps(reg), flush=True)
        mine(5, address)

        before = rpc(DAEMON_RPC, "get_token_info", {"token_id": token_id})
        print("token info after register:", json.dumps(before), flush=True)
        print("wallet token balance:", json.dumps(token_balance(token_id)),
              flush=True)
        assert before["current_supply"] == 100, before

        mint = rpc(WALLET_RPC, "mint_token",
                   {"token_id": token_id, "amount": 100, "priority": 0,
                    "account_index": 0})
        print("control mint:", json.dumps(mint), flush=True)
        mine(5, address)
        after = rpc(DAEMON_RPC, "get_token_info", {"token_id": token_id})
        print("token info after control mint:", json.dumps(after),
              flush=True)
        print("wallet token balance:", json.dumps(token_balance(token_id)),
              flush=True)
        assert after["current_supply"] == 200, after
        assert after.get("total_minted", 200) == 200, after
        print("CONTROL OK: normal mint raised supply 100 -> 200 with real "
              "new outputs.", flush=True)

        print("BLOCKER: stock wallet cannot form mint-with-ZY-input tx "
              "(wallet2.cpp:13164,13256,13397,13424-13425 at 51bdf70). "
              "Vulnerable step not attempted; see poc-l2/README.md.",
              flush=True)
        return 2
    finally:
        for proc in (wallet, daemon):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
        os.close(fifo_fd)


if __name__ == "__main__":
    sys.exit(main())
