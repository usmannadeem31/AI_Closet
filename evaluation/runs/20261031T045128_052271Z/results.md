| Case | Tags | Shape | Meaning | Latency (s) | First failed check |
|---|---|---|---|---|---|
| C01 | normal | pass | pass | 1.467 |  |
| C02 | normal | pass | pass | 1.355 |  |
| C03 | normal | pass | pass | 1.459 |  |
| C04 | normal | pass | pass | 1.509 |  |
| C05 | normal | pass | pass | 1.413 |  |
| C06 | normal | pass | pass | 1.448 |  |
| C07 | normal | pass | pass | 1.374 |  |
| C08 | edge | pass | pass | 0.046 |  |
| C09 | edge | pass | pass | 0.075 |  |
| C10 | edge | pass | pass | 1.456 |  |
| C11 | edge | pass | pass | 0.046 |  |
| C12 | edge | pass | FAIL | 1.616 | requested ['Casual Shoes', 'Sports Shoes']; selected category Socks |

Shape pass:   12/12 (100%, 95% CI 76 to 100%)
Meaning pass: 11/12 (92%, 95% CI 65 to 99%)
Valid but wrong (shape pass, meaning fail): 1
  tag edge:        meaning pass 4/5 (80%, 95% CI 38 to 96%)
  tag normal:      meaning pass 7/7 (100%, 95% CI 65 to 100%)
