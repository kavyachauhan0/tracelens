# Deploy Lens

Use [MANUAL_STEPS.md](MANUAL_STEPS.md), sections 5-7, for the current deployment steps. That guide replaces the earlier Gemini/open-ended-loop instructions.

Recommended setup: one free Render Docker web service serving the API and UI, with your existing Groq key stored in Render's Environment settings. The same model can serve both separate AI roles. No public password, local Docker process or running laptop is required. Vercel is optional for the static frontend.

The blueprint starts in local-analysis mode (`LLM_PROVIDER=mock`) so deployment does not require credentials. Change it to `groq` and enter the key in the cloud to enable the investigator and critic. Local calculations still produce an explicitly labelled report when AI is unavailable.

Free hosting can sleep/restart and loses ephemeral data. Free APIs can reject requests when quota is exhausted. The bounded workflow reduces requests and degrades to computed measurements; it does not promise unlimited AI access or continuous free-host uptime.
