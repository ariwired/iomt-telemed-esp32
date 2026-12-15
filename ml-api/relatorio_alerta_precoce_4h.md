Alerta precoce: prever risco alto (NEWS2 simplificado >= 4) nas próximas 4 h a partir de janelas ainda sem risco alto. 12373 janelas, 97 pacientes, prevalência 7.8%. Validação cruzada agrupada por paciente, 5 folds x 5 repetições (média ± DP entre folds).

| Preditor | AUROC | AUPRC |
|---|---|---|
| NEWS2 atual (linha de base) | 0.746 ± 0.033 | 0.184 ± 0.046 |
| RF instante | 0.719 ± 0.036 | 0.200 ± 0.053 |
| RF instante + tendência | 0.745 ± 0.040 | 0.222 ± 0.061 |

AUPRC de um preditor aleatório = prevalência do evento = 0.078.

| Comparação pareada (mesmos folds) | Δ AUROC | Folds em que o primeiro é melhor | Δ AUPRC |
|---|---|---|---|
| RF instante + tendência vs. RF instante | +0.026 ± 0.012 | 25/25 | +0.022 ± 0.015 |
| RF instante + tendência vs. NEWS2 atual (linha de base) | -0.001 ± 0.026 | 11/25 | +0.038 ± 0.037 |
| RF instante vs. NEWS2 atual (linha de base) | -0.027 ± 0.026 | 2/25 | +0.016 ± 0.034 |
