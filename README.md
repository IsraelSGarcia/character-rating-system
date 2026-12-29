# Character Preference Rating System

A mathematically rigorous, configurable, and data-preserving system for rating fictional characters on a **0 to 10 scale** using **pairwise comparisons** as the primary method of preference elicitation.

The system estimates subjective personal preference rather than objective quality, providing Bayesian uncertainty quantification, information-theoretic comparison selection, explicit tie handling, and seamless round-trip integration with existing character collection JSON schemas.

---

## 1. Mathematical Formulation

### 1.1 Bradley–Terry Model with Davidson Tie Extension
For characters $i$ and $j$ with latent preference strengths $\theta_i, \theta_j \in \mathbb{R}$, let $d_{ij} = \theta_i - \theta_j$. Under Davidson's extension (Davidson, 1970) with tie parameter $\nu > 0$, the probabilities of preference and explicit ties are:

$$P(i > j) = \frac{e^{\theta_i}}{e^{\theta_i} + e^{\theta_j} + \nu e^{(\theta_i + \theta_j)/2}} = \frac{e^{d_{ij}/2}}{e^{d_{ij}/2} + e^{-d_{ij}/2} + \nu}$$

$$P(j > i) = \frac{e^{-d_{ij}/2}}{e^{d_{ij}/2} + e^{-d_{ij}/2} + \nu}$$

$$P(i = j) = \frac{\nu}{e^{d_{ij}/2} + e^{-d_{ij}/2} + \nu}$$

Notice that $P(i > j) + P(j > i) + P(i = j) = 1$. When $\nu \to 0$, this reduces to the classical Bradley–Terry model. When $\theta_i = \theta_j$, $P(i = j) = \frac{\nu}{2 + \nu}$.

### 1.2 Bayesian Regularization & Objective Function
To resolve disconnected comparison graphs, uncompared characters, and extreme win/loss records (which cause standard MLE estimates to diverge to $\pm \infty$), we impose an independent weakly informative Gaussian prior on latent scores:

$$\theta_i \sim \mathcal{N}(\mu_0, \sigma_0^2), \quad \text{default } \mu_0 = 0.0, \sigma_0 = 1.0$$

Given $M$ pairwise comparisons with observed scores $s_k(i) \in \{1.0 \text{ (win)}, 0.5 \text{ (tie)}, 0.0 \text{ (loss)}\}$, the negative log-posterior $f(\theta) = -\ln p(\theta \mid \text{data})$ is:

$$f(\theta) = - \sum_{k=1}^M \ln P_k(y_k) + \frac{1}{2\sigma_0^2} \sum_{i=1}^N (\theta_i - \mu_0)^2$$

### 1.3 Exact Gradient & Hessian
Let $E[s_k(i)] = P(i > j) + \frac{1}{2} P(i = j)$ denote the expected score for character $i$ in comparison $k$. The exact analytic gradient is:

$$\frac{\partial f(\theta)}{\partial \theta_i} = - \sum_{k: i_k = i} \left( s_k(i) - E[s_k(i)] \right) + \frac{\theta_i - \mu_0}{\sigma_0^2}$$

The exact analytic Hessian $H = \nabla^2 f(\theta)$ is:

$$W_{ij} = P(i > j) P(j > i) + \frac{1}{4} \left( P(i > j) + P(j > i) \right) P(i = j) \ge 0$$

$$H_{ii} = \frac{1}{\sigma_0^2} + \sum_{k: i \in \{i_k, j_k\}} W_{i_k j_k}$$

$$H_{ij} = - \sum_{k: \{i_k, j_k\} = \{i, j\}} W_{i_k j_k} \quad (i \ne j)$$

Because $\frac{1}{\sigma_0^2} > 0$ and $W_{ij} \ge 0$, the Hessian $H$ is strictly diagonally dominant:

$$H_{ii} > \sum_{j \ne i} |H_{ij}|$$

Therefore, $H$ is **strictly positive definite** everywhere. The negative log-posterior is strictly convex and possesses a unique global minimum, solved with quadratic convergence via Newton–Raphson with Cholesky factorization.

### 1.4 Posterior Uncertainty (Laplace Approximation)
At the MAP estimate $\hat{\theta}$, the Bayesian posterior distribution is approximated by:

$$\theta \mid \text{data} \approx \mathcal{N}\left(\hat{\theta}, \Sigma\right), \quad \Sigma = H^{-1}$$

The standard error for each character is $SE(\hat{\theta}_i) = \sqrt{\Sigma_{ii}}$. The $100(1 - \alpha)\%$ Bayesian credible interval in latent space is:

$$[\hat{\theta}_i - z_{1-\alpha/2} SE(\hat{\theta}_i), \quad \hat{\theta}_i + z_{1-\alpha/2} SE(\hat{\theta}_i)]$$

### 1.5 Logistic Rating Calibration
Latent scores $\theta_i \in (-\infty, \infty)$ are transformed into the standardized 0–10 rating scale using the logistic function:

$$R_i = \frac{10}{1 + e^{-a(\theta_i - b)}}$$

- **$a > 0$ (Slope):** Preference sensitivity.
- **$b \in \mathbb{R}$ (Center):** Latent score corresponding to median rating $5.0$.
- **Anchor Fitting:** Given two target anchors $(\theta_1, R_1)$ and $(\theta_2, R_2)$, parameters are derived analytically:
  $$y_1 = \text{logit}(R_1 / 10), \quad y_2 = \text{logit}(R_2 / 10) \implies a = \frac{y_2 - y_1}{\theta_2 - \theta_1}, \quad b = \theta_1 - \frac{y_1}{a}$$
- **Credible Interval Propagation:** Because the logistic function is strictly monotonically increasing, credible intervals map directly without loss of coverage:
  $$R_{i, \text{low}} = \frac{10}{1 + e^{-a(\theta_{i, \text{low}} - b)}}, \quad R_{i, \text{high}} = \frac{10}{1 + e^{-a(\theta_{i, \text{high}} - b)}}$$

### 1.6 Adaptive Active Learning (Comparison Selection)
Rather than presenting pairs uniformly at random, subsequent comparisons are selected adaptively to maximize expected information gain. The relative variance between two items under the posterior covariance is:

$$\text{Var}(\theta_i - \theta_j) = \Sigma_{ii} + \Sigma_{jj} - 2\Sigma_{ij}$$

The expected Fisher information contribution (variance reduction) is:

$$I(i, j) = W_{ij} \cdot \left(\Sigma_{ii} + \Sigma_{jj} - 2\Sigma_{ij}\right)$$

Pairs that are close in rating but highly uncertain yield maximum information gain $I(i, j)$, rapidly refining the ranking while avoiding uninformative comparisons between items with established large rating gaps.

---

## 2. Collection JSON Schema Integration

The system natively accepts and produces character collections adhering to your JSON structure:

```json
{
  "version": 2,
  "settings": {
    "sortLeavesBy": "Creation Date",
    "isReverse": false
  },
  "groupConfigs": [
    { "name": "Gender", "active": false },
    { "name": "Series", "active": true },
    { "name": "Rating", "active": true }
  ],
  "items": [
    {
      "id": "char_01_example",
      "name": "Example Character",
      "createdAt": "2025-12-12T04:38:52.553Z",
      "updatedAt": "2025-12-12T04:40:11.236Z",
      "attributes": {
        "Gender": "Male",
        "Series": "Example Series",
        "Rating": 8.7
      }
    }
  ]
}
```

### Key Guarantees:
1. **Numeric Rating Attribute:** Added under `attributes.Rating` as a numeric float (e.g. `8.7`), respecting configured decimal precision.
2. **Defensible Estimates:** Characters with fewer than $K_{\min}$ comparisons (default: 3) omit the `Rating` attribute to prevent misleading precision.
3. **Lossless Round-Trip:** All custom top-level keys, item metadata, unknown attributes, and settings are preserved verbatim.
4. **Group Configurations:** An entry `{ "name": "Rating", "active": true }` is automatically inserted or updated in `groupConfigs`.
5. **No Destructive Overwrites:** Re-importing updated collections matches characters by permanent `id` and updates metadata without discarding comparison history.

---

## 3. Data Preservation Architecture

The system maintains **two independent export artifacts**:
1. **Updated Collection JSON (`characters_rated.json`):** Clean export directly compatible with the source application, containing the new `Rating` attribute.
2. **Complete Data Archive (`character_rating_system_archive.json`):** Full backup preserving:
   - Immutable log of every comparison (UUID, timestamp, sequence number, response time, winner/loser/tie/skip status).
   - Versioned rating snapshots (raw scores $\theta$, $SE$, $95\%$ credible intervals, convergence metrics, calibration parameters).
   - Character database and top-level metadata.

---

## 4. Quick Start

### 4.1 Running the Web Application
Launch the local web server with one click using the batch launcher:

```cmd
run.bat
```
*(Or double-click `run.bat` / `start.bat` in Windows Explorer)*

Alternatively via Python:
```bash
python run.py --port 5050
```

Open [http://127.0.0.1:5050](http://127.0.0.1:5050) in your web browser.

#### Keyboard Shortcuts in Comparison Interface:
- `1` or `←`: Choose Option A (First character)
- `2` or `→`: Choose Option B (Second character)
- `3` or `T` or `↓`: Equally liked (Tie)
- `S` or `Space` or `↑`: Skip this pair
- `Z`: Undo previous comparison

### 4.2 Command Line Interface (CLI)
You can also run all operations from the terminal:

```bash
# Import a character collection JSON
python -m character_rating.cli --db data/characters.db import-collection sample_data/characters_sample.json

# Import a MyAnimeList watched.xml (TV & Movies first by popularity, Top 25 active, rest queued)
python -m character_rating.cli --db data/characters.db import-mal-xml ../anime-list/watched.xml --initial-active 25 --replace

# Admit the next 10 most popular queued items into active comparisons
python -m character_rating.cli --db data/characters.db admit 10

# Interactive pairwise comparisons in terminal
python -m character_rating.cli --db data/characters.db compare

# View current rankings table
python -m character_rating.cli --db data/characters.db rankings

# View model diagnostics & graph coverage
python -m character_rating.cli --db data/characters.db diagnostics

# Export updated collection JSON
python -m character_rating.cli --db data/characters.db export-collection data/characters_rated.json

# Export complete system archive
python -m character_rating.cli --db data/characters.db export-archive data/system_archive.json
```

### 4.3 Running Automated Tests
Run the comprehensive test suite (46 tests covering statistical proofs, gradient checks, calibration, collection I/O, open-web image discovery, API, and Playwright Chromium UI):

```bash
python -m pytest -v
```

---

## 5. Project Structure

```
character-rating-system/
├── character_rating/
│   ├── config.py                 # Configuration dataclasses & Bayesian defaults
│   ├── service.py                # Central service orchestrating state & estimation
│   ├── mal_import.py             # MyAnimeList XML parser, popularity sorter & metadata resolver
│   ├── cli.py                    # Complete command-line interface
│   ├── image_search.py           # Anime & character open-web image discovery
│   ├── models/
│   │   ├── bradley_terry.py      # Bradley-Terry + Davidson MAP & Laplace covariance
│   │   ├── calibration.py        # Logistic calibration & reference point solvers
│   │   ├── adaptive_sampler.py   # Bayesian active learning pair selection
│   │   └── diagnostics.py        # Coverage, information criteria, head-to-head stats
│   ├── storage/
│   │   ├── database.py           # SQLite repository with atomic transactions & WAL
│   │   ├── collection_io.py      # Lossless collection JSON parsing & rating injection
│   │   └── archive.py            # Complete system archive import & restore
│   └── web/
│       ├── app.py                # Flask application factory
│       ├── routes/
│       │   ├── api.py            # REST API endpoints
│       │   └── views.py          # HTML dashboard views & favicon
│       ├── static/
│       │   ├── css/style.css     # Clean responsive dark-theme design
│       │   └── js/app.js         # Single-page application controller & Canvas charts
│       └── templates/
│           └── index.html        # Main dashboard UI
├── tests/
│   ├── test_bradley_terry.py     # Analytic gradient & Hessian finite-difference tests
│   ├── test_calibration.py       # Logistic calibration & anchor fitting tests
│   ├── test_adaptive.py          # Active learning information-gain tests
│   ├── test_collection_io.py     # Roundtrip JSON preservation tests
│   ├── test_storage.py           # Database, undo, and snapshot tests
│   ├── test_api.py               # REST API integration tests
│   ├── test_service.py           # Full service lifecycle workflow tests
│   └── test_browser_ui.py        # Playwright authentic Chromium browser verification
├── sample_data/
│   └── characters_sample.json    # Example collection matching schema
├── run.py                        # Entry point to launch the web application
└── README.md                     # Comprehensive documentation
```
