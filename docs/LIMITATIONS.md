# Limitations and risks

## Platform and data access

| Limitation | Impact | Mitigation |
|---|---|---|
| **Unaudited YouTube API projects can only upload private videos** | Auto-publishing public videos is impossible until Google approves the project | Approval-first workflow anyway; make videos public in YouTube Studio by hand until the audit passes; apply for the audit once the channel has a consistent track record |
| YouTube Data API quota (10,000 units/day) | ~6 uploads/day max and few searches | Cache, use `videos.list`/`mostPopular` (1 unit) instead of `search.list` (100), batch, apply for more quota later |
| Google Trends has no generally available official API | Trend momentum from Google is unavailable unless alpha access is granted | Wikipedia pageviews, YouTube most-popular and Reddit rising as momentum signals; never scrape |
| TikTok Creative Center and Instagram trends have no public API | Those platforms cannot be scanned | Shown as unavailable in the dashboard; no scraping |
| Reddit commercial use | A monetised channel may count as commercial use | Low-volume read-only use; review/apply under Reddit's Data API terms when revenue starts |
| YouTube Analytics data delay | Metrics lag 24-72 h | Snapshot schedule at 24 h / 48 h / 7 d; never fill gaps with public view counts |

## Content and business

| Risk | Detail | Mitigation |
|---|---|---|
| **YouTube "inauthentic / mass-produced content" policy** | Channels of templated, repetitive AI content are demonetised or limited | Daily target capped low (3-5), QC threshold 85, strong originality scoring, a consistent recognisable visual identity, human approval |
| 5-10 s format | Very little room to inform; risk of trivial content | Scriptwriter flags topics that need longer formats instead of compressing them; duration is a setting |
| Factual errors | AI can hallucinate | Research records with multiple sources, verified vs speculative claims, flags; no factual video without a research record; human review |
| Copyright | Music, footage, characters | Original animation only, licensed/CC0 audio with licence stored, no third-party footage |
| Synthetic content disclosure | YouTube requires disclosure of realistic altered/synthetic media | `videos.synthetic_disclosure` stored per video and set on upload where the API supports it; animated, clearly unrealistic content generally does not require it |
| Trending ≠ viral | Momentum doesn't guarantee views | Strategist scores six factors and learns from real retention, not trend score alone |
| Local model quality (Tier 1) | A 7B local model writes flatter scripts and is unreliable as a fact-checker | Facts verified against sources outside the model, several script candidates with rule checks, human approval of every idea and video; upgrade the Scriptwriter first when revenue allows |
| Revenue timeline | Monetisation thresholds take months | Treat the first 3 months as a learning phase; stay on Tier 1 until revenue covers upgrades |

## Technical (current build)

- Phase 1 has **no login**. Run it only on your own machine; ports are bound to localhost.
- None of the 12 agents is implemented yet; pipelines start, run the engine, and stop at the first agent with `not_implemented`.
- Docker images were not built in the development sandbox (its network blocks Docker Hub and Debian mirrors); the compose file is validated and the same services were run and tested directly. First `docker compose up --build` on your machine is the remaining check.
- Rendering 1080×1920 with Remotion on CPU takes roughly 30-90 s per 10 s clip depending on the machine; fine for 3-5 videos/day.
- Piper voices are good but recognisably synthetic compared with premium TTS.
