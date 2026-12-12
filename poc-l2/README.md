# Beldex PoC Level 2 — private regtest end-to-end (51bdf70)

Status: **builder tx kustom sudah dibangun; Level 2 terbukti hanya bila
run GitHub Actions hijau dengan bukti supply naik** (penanda
`POC_L2_PROVEN` di log). Level 1 (unit test) sudah membuktikan lubangnya
di level verifier; Level 2 membuktikannya end-to-end di rantai privat.

## Yang dibuktikan harness (`run_poc_l2.py`)

Di runner GitHub Actions, rantai privat sendiri:

1. `beldexd --offline --fixed-difficulty=1` (tanpa `--regtest`: dengan
   `--regtest`, `core::init` mengabaikan override) +
   `--integration-test-hardforks-override 1:1,...,22:12` (build dengan
   `-DBUILD_INTEGRATION=ON`). Tanpa override, jadwal regtest memutar ulang
   hardfork mainnet yang berhenti di HF21
   (`src/cryptonote_core/cryptonote_core.cpp:795-801`,
   `src/cryptonote_basic/hardfork.cpp:37-50`), jadi privacy token (HF22)
   tidak pernah aktif. Testnet memang punya HF22 di tinggi 4.242.200
   (`hardfork.cpp:65`) — tidak dipakai, itu jaringan publik.
   Fork pertama di tinggi 1 (bukan 0), meniru tabel mainnet/testnet:
   blok genesis selalu versi 1.0, dan `basic_block_checks` menolaknya
   bila hf1 sudah aktif di tinggi 0 (minor 0 < 1, "invalid version 1.0;
   current: 1.1" — kegagalan run 48954170895).
2. Wallet sekali pakai (`beldex-wallet-rpc --regtest`), mining ke wallet
   itu sampai cukup untuk collateral registrasi 10.000 BDX + fee
   (`src/beldex_economy.h:154,191-195`; fakechain memakai angka mainnet).
3. Register token (supply awal 100, maks 1000, 0 desimal) via RPC
   `register_privacy_token`, konfirmasi, baca `get_token_info`
   (`current_supply`, `total_minted`) + saldo token wallet.
4. Kontrol: mint normal 100 via RPC `mint_token` → supply 100 → 200
   dengan output baru yang nyata, saldo token wallet 200.
5. Langkah rentan: builder kustom (`beldex-poc-mint-with-input`)
   membangun mint yang ikut membelanjakan input ZY 100, declared 100,
   outputs 60+40, relay ke daemon privat, tambang konfirmasi.
   Bukti yang dituntut harness: `current_supply`/`total_minted`
   200 → 300 sementara saldo token wallet tetap 200. Asersi gagal atau
   builder error = harness gagal eksplisit (exit non-nol), bukan hijau
   palsu.

## Kenapa perlu builder kustom

Tx rentan adalah mint yang ikut membelanjakan input ZY 100 dengan
declared 100 dan outputs total 100. Wallet stok tidak bisa membentuknya.
Di `create_transactions_2()` (`src/wallet/wallet2.cpp`, commit 51bdf70):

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
hanya menerima token_id + amount.

## Cara builder bekerja

- `mint_with_input_builder.cpp` — program kecil: buka wallet regtest
  sekali pakai (FAKECHAIN), refresh, bangun TDO mint persis seperti RPC
  stok, panggil builder, relay via `wallet2::commit_tx`, cetak hash.
- `wallet2_mint_with_input.cpp` — definisi
  `wallet2::create_token_mint_with_input_tx_poc` (dideklarasikan di
  `src/wallet/wallet2.h`). File ini hanya dikompilasi ke executable PoC
  (`poc-l2/CMakeLists.txt`), TIDAK masuk library wallet, jadi binary
  stok tidak mengandung kode ini. Isinya: pilih satu transfer ZY tepat
  sebesar declared + input BDX untuk fee/burn, ambil decoy via
  `wallet2::get_outs`, siapkan `tx_source_entry` persis seperti
  `transfer_selected_rct`, destinasi ZY 60/40 + change BDX, lalu
  `cryptonote::construct_tx_and_get_tx_key` dengan
  `txtype::mint_token`. Semua proof (surjection, balance gaya 51bdf70
  `P = sum(pseudo-in) - sum(out)` tanpa komitmen emisi C, range proof
  bulletproofs+, composition + ownership proof, ZY_sig, sisi fee native
  genRctSimple) dibuat oleh `construct_tx` tree ini sendiri.
- Perubahan di luar `poc-l2/`: deklarasi method di
  `src/wallet/wallet2.h`, satu baris `add_subdirectory(poc-l2)` di
  `CMakeLists.txt` akar (build saja), dan perbaikan konversi tipe
  integration-test di `src/cryptonote_core/cryptonote_core.cpp`
  (lihat di bawah). Kode validasi/konsensus
  (`verTokenProofs`, `check_tx_*`, `token_history_utils`, dsb.) tidak
  diubah sama sekali.

## Perbaikan kompilasi integration-test (fork-only)

Run L2 pertama (48936218473) gagal di langkah build dengan
`-DBUILD_INTEGRATION=ON`:

```
src/cryptonote_core/cryptonote_core.cpp:590:63: error: could not convert
'integration_test_hardforks' from 'vector<pair<unsigned char, long
unsigned int>>' to 'vector<cryptonote::hard_fork>'
```

Penyebab: blok `#if BELDEX_ENABLE_INTEGRATION_TEST_HOOKS` di
`core::init()` membangun `vector<pair<uint8_t, uint64_t>>`, padahal
`cryptonote::test_options::hard_forks` adalah
`vector<cryptonote::hard_fork>` (`hard_fork{hf version, uint8_t
mnode_revision, uint64_t height, time_t time}`). Kode ini tidak
pernah terkompilasi di 51bdf70 dan masih sama persis di HEAD upstream
403c1c9 (tidak ada commit yang menyentuh file ini sejak 51bdf70).

Perbaikan (2 baris + komentar, hanya di dalam blok integration-test):
vector-nya menjadi `vector<cryptonote::hard_fork>` dan tiap entri
dibangun sebagai `hard_fork{hf(version), 0, height, 0}`.
`mnode_revision`/`time` tidak dipakai di jalur override fakechain
(`time` hanya dipakai `static_assert` tabel hardfork), jadi 0 aman.
Ini murni konversi tipe agar opsi `--integration-test-hardforks-override`
bisa dipakai mengaktifkan HF22 di chain privat; BUKAN perubahan
validasi/konsensus dan tidak mengubah aturan hardfork jaringan mana
pun (override hanya berlaku bila argumen integration-test diberikan).

## Batasan

Free-only; hanya regtest privat sendiri di runner. Dilarang mainnet dan
public testnet; tanpa BDX asli; wallet sekali pakai di runner, bukan
wallet/seed siapa pun. Belum ada submit ke HackenProof.

## BLOCKER mining HF12 (run 48964911087, 12 Des 2026)

Mining macet di height 5 (titik aktivasi HF12 di override kita).
Penyebabnya di tree 51bdf70, bukan harness: pasangan kunci hardcoded
security signature di `src/cryptonote_core/blockchain.cpp` tidak cocok.
`skey_string` (baris 1799) menurunkan pubkey
`ac288ec15ba75ba740e998ffee812cc6544fd56a13687b70e6e4b841345e69f0`,
tetapi penandatanganan template (baris 1802) dan validasi
`add_new_block` (baris 5524) sama-sama memakai pkey
`96069fc5b64e6d1b017f533f8189b8f198dfef5bf436b7b34877fef27c434b1b`.
Akibatnya setiap blok non-POS di hf>=12 gagal cek security signature
dan ditolak diam-diam; miner berputar selamanya di height 5. Tidak ada
RPC `generateblocks` di tree ini, dan blok POS butuh quorum master
node, jadi tidak ada jalur harness-saja melewati HF12. Perbaikan yang
diusulkan (fork-only, butuh persetujuan eksplisit karena menyentuh
baris validasi): samakan `pkey_string` di kedua tempat ke pubkey
turunan skey yang sudah ada, sehingga signature tetap wajib dan
terverifikasi seperti maksud aslinya.
