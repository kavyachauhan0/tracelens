# Free API behavior

The active workflow normally uses two or three requests (simple non-mean summaries skip the planning request): choose a relevant analysis, write a natural-language answer from the measured facts, then independently review the answer and findings. Calculations stay in controlled code. Each answer sentence references actual findings; unknown references, unsupported numbers and explicit causal overclaims are withheld before critic review. Only critic-accepted AI sentences appear in the final answer. A shared cap of four provider attempts includes JSON repair. Provider requests have a 12-second timeout by default. The application does not enable paid billing or upgrade accounts.

A quota failure does not trigger a long retry loop. The app keeps the baseline and any successful follow-up, marks AI assistance/review as unavailable, and uses a bounded local follow-up where applicable. A process-local cooldown avoids repeatedly contacting a failed provider: normally 30-120 seconds for a transient failure, one hour after daily quota exhaustion. This is a conservative cooldown, not a promise about the provider's actual reset time. A separate critic provider can still have its own quota; this workflow does not attempt another critic after the investigator provider fails.

Reviewed results are cached for 24 hours, capped at 50 entries, for the same uploaded dataset, question, selected columns and workflow configuration. They are labelled cached and use zero additional calls. A changed dataset fingerprint invalidates the entry. Failed-AI local reports do not get cached as completed AI reviews. Cache/history are temporary on free ephemeral hosting.

To test freely, uncheck Enable AI investigator and critic, run `python -m pytest -q` using the project's virtual environment, or run `python -m eval.reliability`. Those paths compute actual results without calling a model. This tests calculations and failure behavior; it does not prove real-model reasoning quality. Use the opt-in live check for a small real integration test.

The current student-question live check completed with three requests, 3,917 reported tokens, three accepted answer sentences and zero tool errors in 5.75 seconds. See [the saved evidence](eval/results/question-answer-students/results.md). Earlier two-request ecommerce results are historical; the additional drafting request restores readable question-focused answers.

The limits of your provider account still apply across other applications and visitors. A public demonstration may exhaust its free quota; useful local analysis continues, but AI features remain unavailable until the provider permits them again. Local Ollama has not been added; it would require running hardware and would not provide a public fallback while your laptop is off.

Follow [MANUAL_STEPS.md](MANUAL_STEPS.md) for current `.env` values and deployment.

The release audit exercised nine final live cases and focused retests using 34 total requests, paced to respect the free token window. See [the audit](eval/results/release-audit/results.md). Unsupported questions and unmatched measures spend no model quota. Cloud builds use the tested Linux dependency lock.
