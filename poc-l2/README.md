# Beldex PoC Level 2 — private regtest end-to-end (51bdf70)

Status: **harness siap, langkah rentan terhalang wallet bawaan** (bukan
konsensus). Level 1 (unit test) sudah membuktikan lubangnya; dokumen ini
mencatat persis kenapa Level 2 tidak bisa dibuktikan hanya dengan wallet
stok, dan apa yang harness ini tetap buktikan.

## Yang dibuktikan harness (`run_poc_l2.py`)

Di runner GitHub Actions, rantai privat sendiri:

1. `beldexd --regtest --offline --fixed-difficulty=1` +
   `--integration-test-hardforks-override 1:0,...,22:11` (build dengan
   `-DBUILD_INTEGRATION=ON`). Tanpa override, jadwal regtest memutar ulang
   hardfork mainnet yang berhenti di HF21
   (`src/cryptonote_core/cryptonote_core.cpp:795-801`,
   `src/cryptonote_basic/hardfork.cpp:37-50`), jadi privacy token (HF22)
   tidak pernah aktif. Testnet memang punya HF22 di tinggi 4.242.200
   (`hardfork.cpp:65`) — tidak dipakai, itu jaringan publik.
2. Wallet sekali pakai (`beldex-wallet-rpc --regtest`), mining ke wallet
   itu sampai cukup untuk collateral registrasi 10.000 BDX + fee
   (`src/beldex_economy.h:154,191-195`; fakechain memakai angka mainnet).
3. Register token (supply awal 100, maks 1000, 0 desimal) via RPC
   `register_privacy_token`, konfirmasi, baca `get_token_info`
   (`current_supply`, `total_minted`) + saldo token wallet.
4. Kontrol: mint normal 100 via RPC `mint_token` → supply 100 → 200
   dengan output baru yang nyata.

## Blocker: wallet stok tidak bisa membentuk tx rentan

Tx rentan adalah mint yang ikut membelanjakan input ZY 100 dengan
declared 100 dan outputs total 100. Di `create_transactions_2()`
(`src/wallet/wallet2.cpp`, commit 51bdf70):

- baris 13164: untuk mint, `token_needed_money` tidak pernah diisi
  ("minted token outputs do not require wallet token inputs");
- baris 13256: cek saldo token dilewati untuk register/mint;
- baris 13392-13397: destinasi mint dimuat di muka, `adding_fee = true`,
  sehingga loop seleksi hanya mengambil input native BDX untuk fee;
- baris 13424-13425: `preferred_token_inputs` hanya dipilih bila BUKAN
  register/mint.

Permukaan perintahnya juga tidak memberi jalan: CLI
`mint_token [index=...] [<priority>] <token_id> <amount>`
(`src/simplewallet/simplewallet.cpp:489,8289`) dan RPC `mint_token`
(`src/wallet/wallet_rpc_server_commands_defs.h:2757`) hanya menerima
token_id + amount; `account_index`/`subaddr_indices` hanya memilih output
BDX pembayar fee. Register sama: `register_privacy_token <json_filename>`
(CLI) / `register_privacy_token` (RPC), tanpa input token.

Sesuai batasan tugas, kode wallet/konsensus TIDAK diubah untuk memaksa
tx ini. Harness berhenti dengan exit 2 dan pesan BLOCKER setelah kontrol
lolos, supaya hasil run tidak pernah terbaca sebagai "Level 2 terbukti".

## Jalan keluar yang tersisa (keputusan terpisah)

Builder tx kustom memakai library kripto tree ini (seperti helper
`make_emission` di Level 1, tapi dengan output ZY + input native + fee +
range proof nyata dari wallet privat, lalu relay ke daemon privat dan
amati `get_token_info`). Itu pekerjaan baru yang lebih besar; bukan
bagian harness ini.
