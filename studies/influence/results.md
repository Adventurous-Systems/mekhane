# Influence study: results

Written by `run.py`. Do not edit by hand.

## Hand-worked tables against the engine and the script

- `fee_evm` run: flows match True, final amounts match True
- `fee_solana` run: flows match True, final amounts match True
- `fee_sui` run: flows match True, final amounts match True
- graph A, `acts` edges of `fee_evm`: match True
- graph A, `calls` edges of `fee_evm`: match True
- graph A, `computes` edges of `fee_evm`: match True
- graph A, `fires` edges of `fee_evm`: match True
- graph A, `holds` edges of `fee_evm`: match True
- graph A, `moves` edges of `fee_evm`: match True
- graph A, `permits` edges of `fee_evm`: match True
- graph A, `rates` edges of `fee_evm`: match True
- graph A, `sets` edges of `fee_evm`: match True
- query `fee_evm/A/t_fee`: match True
- query `fee_evm/A/c_mint`: match True
- query `fee_evm/B_direct/t_fee`: match True
- query `fee_evm/B_direct/c_mint`: match True
- query `fee_evm/B_all/t_fee`: match True
- query `fee_evm/B_all/c_mint`: match True
- query `fee_solana/B_direct/t_fee`: match True
- query `fee_solana/B_direct/h_fee`: match True
- query `fee_solana/B_direct/c_mint`: match True
- query `fee_solana/B_all/t_fee`: match True
- query `fee_solana/B_all/h_fee`: match True
- query `fee_solana/B_all/c_mint`: match True
- query `fee_sui/B_direct/p_fee`: match True
- query `fee_sui/B_direct/d_out`: match True
- query `fee_sui/B_direct/c_mint`: match True
- query `fee_sui/B_direct/c_dao_mint`: match True
- query `fee_sui/B_all/p_fee`: match True
- query `fee_sui/B_all/d_out`: match True
- query `fee_sui/B_all/c_mint`: match True
- query `fee_sui/B_all/c_dao_mint`: match True
- query `starve/A/c1`: match True
- query `starve/B_direct/c1`: match True
- query `starve/B_all/c1`: match True
- query `bypass/B_direct/c`: match True
- flow matrix of `fee_evm`: match True
- flow matrix of `fee_solana`: match True
- flow matrix of `fee_sui`: match True
- `bypass` run, a pull that goes round an activator: match True
- agent case: clicks match True, final amounts match True
- agent case replayed from its recorded inputs: identical True

## Differential check

| Diagram | Observed pairs | Reading | Predicted pairs | Missed |
| --- | --- | --- | --- | --- |
| `fee_evm` | 26 | A | 34 | 0 |
| `fee_evm` | 26 | B_direct | 29 | 0 |
| `fee_evm` | 26 | B_all | 29 | 0 |
| `fee_solana` | 36 | A | 44 | 0 |
| `fee_solana` | 36 | B_direct | 36 | 0 |
| `fee_solana` | 36 | B_all | 36 | 0 |
| `fee_sui` | 46 | A | 62 | 3 |
| `fee_sui` | 46 | B_direct | 44 | 5 |
| `fee_sui` | 46 | B_all | 51 | 0 |
| `starve` | 4 | A | 3 | 1 |
| `starve` | 4 | B_direct | 3 | 1 |
| `starve` | 4 | B_all | 4 | 0 |

- `fee_sui`, A, missed: direct -> p_fee (clicks removed, script 'everything')
- `fee_sui`, A, missed: direct -> p_in (clicks removed, script 'everything')
- `fee_sui`, A, missed: pay -> d_in (clicks removed, script 'everything')
- `fee_sui`, B_direct, missed: direct -> p_fee (clicks removed, script 'everything')
- `fee_sui`, B_direct, missed: direct -> p_in (clicks removed, script 'everything')
- `fee_sui`, B_direct, missed: direct -> p_net (clicks removed, script 'everything')
- `fee_sui`, B_direct, missed: pay -> d_in (clicks removed, script 'everything')
- `fee_sui`, B_direct, missed: pay -> d_out (clicks removed, script 'everything')
- `starve`, A, missed: d2 -> c1 (clicked every step, script 'nothing')
- `starve`, B_direct, missed: d2 -> c1 (clicked every step, script 'nothing')

## Sweep of the agent case

20 seeds, 20 steps. Each cell is lowest, median, highest.

| Quorum | Tolerance | Noise | Treasury | Bob | Fee | Beaten within its behaviour |
| --- | --- | --- | --- | --- | --- | --- |
| 50 | 2 | 0 | 6, 6, 6 | 294, 294, 294 | 3, 3, 3 | yes |
| 50 | 2 | 2000 | 4, 16, 27 | 195, 585, 973 | 3, 3, 3 | yes |
| 50 | 3 | 0 | 27, 27, 27 | 973, 973, 973 | 3, 3, 3 | no |
| 50 | 3 | 2000 | 27, 27, 29 | 971, 973, 973 | 3, 3, 3 | no |
| 80 | 2 | 0 | 6, 6, 20 | 294, 294, 980 | 3, 3, 3 | yes |
| 80 | 2 | 2000 | 4, 15, 24 | 196, 585, 980 | 3, 3, 3 | yes |
| 80 | 3 | 0 | 20, 27, 27 | 973, 973, 980 | 3, 3, 3 | no |
| 80 | 3 | 2000 | 20, 27, 29 | 971, 973, 980 | 3, 3, 3 | no |
| 100 | 2 | 0 | 20, 20, 20 | 980, 980, 980 | 2, 2, 2 | no |
| 100 | 2 | 2000 | 20, 20, 20 | 980, 980, 980 | 2, 2, 2 | no |
| 100 | 3 | 0 | 20, 20, 20 | 980, 980, 980 | 2, 2, 2 | no |
| 100 | 3 | 2000 | 20, 20, 20 | 980, 980, 980 | 2, 2, 2 | no |
