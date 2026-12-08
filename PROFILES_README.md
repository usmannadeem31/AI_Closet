# Household profiles (local demo)

Start AI Closet with `bash start_gui.sh`. Use **Whose wardrobe?** in the sidebar to switch profiles, or **Profiles & plan** to add a profile and edit its name, clothing preference, style, sizes and per-item shopping budget.

The proposed demo plans are Personal ($2.99/month, one profile), Plus ($4.99/month, one profile) and Family ($6.99/month, three profiles). Family is selected initially to demonstrate the feature. There is no payment collection, billing integration or AI usage quota enforcement. Personal and Plus currently have the same implemented feature access; differences in AI allowances are a proposed product direction, not enforced entitlements. Existing Free demo accounts migrate to Personal without a charge or changes to wardrobe data. The profile count limit is enforced by the server. A downgrade that would exceed the new limit is rejected without deleting anyone's data.

Existing clothing stays in the first profile and its original `data/wardrobe.sqlite3` database. Additional profiles start empty and use `data/profiles/<id>/wardrobe.sqlite3`. Household settings and preferences are in `data/account.sqlite3`. These local files are ignored by Git. Back up the entire data directory to retain all profiles.

Wardrobe lists, photos, edits, drafts, AI wardrobe lookups and generated-preview access use the selected profile. Requests capture profile context independently, so simultaneous browser tabs can select different profiles. Recent answers remain in browser session storage, separately keyed by profile. Switching profiles reloads the page and discards unsaved form entries. The clothing library, library demo selection and GPU/model are shared. Saved preferences are supplied to new AI requests, but model adherence and clothing fit are not guaranteed. The starter-clothes button still explicitly adds men's clothes; it does not infer a profile's preferences.

Profiles share access to the local household app and are not separate authenticated accounts. Everyone with app access can switch to another profile. Authentication, permissions, per-member logins, paid quotas and billing remain future work. Prices are presentation proposals, not validated hosting-cost estimates.

Run boundary tests using the project environment:

```bash
PYTHONPATH=web python -m unittest discover -s web -p 'test_profiles.py' -v
```

Tests use temporary databases and mocked AI responses: three-profile limits, safe downgrade rejection, cross-profile draft/photo/edit access, concurrent request isolation, wardrobe lookup routing, personalized-advice routing and preview access. They are not evidence of real-model accuracy or individual-account security.
