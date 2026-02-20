# Bayesian Metrics in Text Corpora Analysis

## Initial Ideas: Proportion of Words

- Proportion of word $w$ in corpus subset $i$: $p_i(w) = \frac{n_i(w)}{n_i}$ where $n_i(w)$ is the count of $w$ in subset $i$ and $n_i$ is total tokens.
- Comparing proportions across groups (e.g. Republican vs Democratic speech) gives a sense of distinctive vocabulary.

## Initial Ideas: Odds Ratio

**Definition: Odds ratio**

Defined as $O_{w_i} = \frac{1}{f}\frac{u}{w}$ where $w$ is the proportion of word $w$ in corpus subset $i$. Often denoted $\theta$ in the literature.

**Between two groups:**

The odds ratio between groups $i$ and $j$ is $\frac{w^{(ij)}}{w} = \frac{O_g}{w}$ where $O_g$ is the odds in group $g$.

**Log-Odds Ratio:**

$\log(O_{w_i}) - \log(O_{w_j})$ — subtract log-odds to get a symmetric measure on the real line; useful for regression and interpretation.

## Odds Ratio in Congressional Data

| Word | Odds Ratio | Freq (R) | Freq (D) |
| --- | --- | --- | --- |
| spending | -66.26 | 50 | 200 |
| obamacare | -59.90 | 30 | 150 |
| wealthiest | 40.78 | 180 | 20 |

## Dirichlet Prior

- Model: $y(i) \sim \text{Multinomial}(n(i), \pi(i))$ with $\pi \sim \text{Dirichlet}(\alpha)$.
- Generative story: draw $\pi \sim \text{Dirichlet}(\alpha)$, then for each document $i$ draw $y(i) \sim \text{Multinomial}(n(i), \pi)$.

## Variance

The variance of the log-odds estimator involves terms like $\frac{(w_i - w_j)}{d_i d_j}$ and sums over corpus statistics; see the full derivation in the reference.

## Takeaways

- Use **single \$** for all math in Lucidnotes; each equation in **one line** (no newlines inside \$...\$).
- Inline math like $O_{w_i} = \frac{1}{f}\frac{u}{w}$ fits in the sentence; display math only when needed for long derivations.
