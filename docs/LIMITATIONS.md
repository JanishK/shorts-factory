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

- The login is a single shared password (`DASHBOARD_PASSWORD`), off until you set it. Ports are bound to localhost; put HTTPS in front before exposing it anywhere.
- All 12 agents and the publisher work. Analytics was tested against a mock of the YouTube Analytics API's documented report format; real numbers start about 3 days after your first upload.
- Experiments compare averages of % viewed between variants. Videos also differ in topic and timing, so a conclusion needs several videos per variant and can stay open for weeks when the variants perform alike. Only style and voice can be applied as defaults; hook length is a finding for you to use when editing scripts.
- Marketing drafts are posted by you. Reddit rules are read only when Reddit API keys are set; otherwise each draft says the rules were not checked. Referral clicks are not collected automatically: YouTube Analytics reports outside traffic by site, not by UTM tag.
- The YouTube connection and uploads were tested against a mock of Google's documented API; the first real connect and upload happen on your machine. Custom thumbnails are not uploaded: YouTube picks the Shorts frame.
- Docker images were not built in the development sandbox (its network blocks Docker Hub and Debian mirrors); the compose file is validated and the same services were run and tested directly. First `docker compose up --build` on your machine is the remaining check.
- Rendering is about 15-25 s of CPU per 10-second video (measured in the build sandbox, 4 cores). The look is clean motion graphics (shapes, icons, a mascot, kinetic text), not illustrated or 3D-rendered animation; the "educational 3D" style is extruded 2D.
- Piper voices could not be downloaded in the build sandbox, so tests use a tone-per-word stand-in. The first real narration happens on your machine; listen to each personality once.
- Word timings are estimated from phoneme counts within each sentence. They are close enough for 2-3 word caption groups, but not frame-exact.
- Grammar and tone are not checked automatically; you review them in Video Studio.
- Piper voices are good but recognisably synthetic compared with premium TTS.
