# Local training safeguards

Run SafeStep on a trusted computer at 127.0.0.1. Keep the ZIP free of real contact details, API keys, .env files, databases, volunteer links, credentials and logs. Use a fresh directory and back up any older local database before testing upgrades.

The generated PIN controls a shared local coordinator role. Missing PIN configuration disables privileged operations. Individual staff accounts, MFA, HTTPS hosting, centralized rate limits, independent identity verification and a reviewed retention policy are outside this prototype. A coordinator verifies sample volunteer profiles manually. The program does not verify qualifications with outside authorities. Never dispatch anyone to an incident based on this demo.

Practice requests, assignments, volunteer registrations, audit entries, plans and datasets are stored locally in SQLite. Contact fields and GPS on requests are cleared on cancellation or resolution. The database and its backups are unencrypted. Volunteer records, audit entries and browser receipts may remain after use. PINs and tokens grant privileged access. Keep them private and revoke volunteer links when done. Use the launcher to keep access logging disabled.

Use fictional data only. Weather queries use configured city coordinates. No personal details are needed for Gemini planning. When enabled, only the selected city, risk context and playbook choices should go to Gemini. Detailed maps contact OpenStreetMap. Do not enable location sharing for a classroom presentation.

For a clean demonstration, stop the app, archive the local data/safestep.db privately if needed and move it out of the project. Clear site data for the displayed localhost origin in your browser. This removes saved check-ins, offline queues and browser receipts, so first make sure you no longer need them. Restart to create fresh local data.

Before any public use, have qualified reviewers validate the rules, safety content and translations. Arrange reliable warning feeds, trained responders, documented escalations, secure hosting and privacy review. Test outages, delivery, recovery and unauthorized access in a controlled setting. Never publish the development server.
