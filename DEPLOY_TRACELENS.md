# Deploy TraceLens

Follow [MANUAL_STEPS.md](MANUAL_STEPS.md), sections 4-6. Start with [GITHUB_UPLOAD.md](GITHUB_UPLOAD.md) to push the prepared repository.

The recommended setup is one Render Docker web service serving the API and UI. The root render.yaml starts with LLM_PROVIDER=mock, so real local calculations work without credentials. Add the Groq key privately to the hosting environment for investigator/critic assistance. Visitors do not need Python, Docker or your laptop to be running. A separate Vercel frontend is optional.

Free hosting can sleep and lose temporary data; provider quotas still apply. Read the current limits linked from the manual. No cloud publication has been performed automatically.
