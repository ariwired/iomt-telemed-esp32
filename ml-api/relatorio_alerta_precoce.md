Alerta precoce: prever risco alto (NEWS2 simplificado >= 4) nas próximas 2 h a partir de janelas ainda sem risco alto. 12210 janelas, 97 pacientes, prevalência 4.4%. Validação cruzada agrupada por paciente, 5 folds x 5 repetições (média ± DP entre folds).

| Preditor | AUROC | AUPRC |
|---|---|---|
| NEWS2 atual (linha de base) | 0.775 ± 0.030 | 0.128 ± 0.026 |
| RF instante | 0.754 ± 0.038 | 0.161 ± 0.048 |
| RF instante + tendência | 0.776 ± 0.039 | 0.172 ± 0.054 |

AUPRC de um preditor aleatório = prevalência do evento = 0.044.

| Comparação pareada (mesmos folds) | Δ AUROC | Folds em que o primeiro é melhor | Δ AUPRC |
|---|---|---|---|
| RF instante + tendência vs. RF instante | +0.022 ± 0.014 | 24/25 | +0.011 ± 0.022 |
| RF instante + tendência vs. NEWS2 atual (linha de base) | +0.001 ± 0.025 | 11/25 | +0.044 ± 0.041 |
| RF instante vs. NEWS2 atual (linha de base) | -0.021 ± 0.022 | 3/25 | +0.033 ± 0.034 |
