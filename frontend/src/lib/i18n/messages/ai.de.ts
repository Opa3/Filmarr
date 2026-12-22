/** „KI“: Anbieter, Schlüssel und Grenzen eines Sprachmodells (FP-23). */
const messages = {
	'ai.tab': 'KI',
	'ai.settings.title': 'KI',
	'ai.settings.description':
		'Ein Sprachmodell kann Titel vorschlagen und bei Eingriffen raten. Es ändert nie selbst etwas: Ein Mensch bestätigt jeden Vorschlag. Hier stehen Anbieter, Schlüssel und Grenzen; was die KI tun darf, schaltest du in den Bereichen der Seiten einzeln ein. Nach der Installation ist alles aus, und solange kein Anbieter gewählt ist, geht nichts an ein Modell.',
	'ai.settings.fallback1': 'Ersatz 1',
	'ai.settings.fallback2': 'Ersatz 2',
	'ai.settings.fallback3': 'Ersatz 3',
	'ai.settings.limits': 'Grenzen',
	'ai.settings.none': 'Keiner',
	'ai.settings.test': 'Anbieter testen',
	'ai.usage.title': 'Verbrauch',
	'ai.usage.text': 'Was die KI gebraucht hat, im Vergleich zu den Grenzen oben.',
	'ai.usage.none':
		'Es ist noch kein Anbieter eingerichtet. Solange keiner gewählt ist, geht nichts an ein Modell.',
	'ai.usage.provider': 'Anbieter',
	'ai.usage.model': 'Modell',
	'ai.usage.tokens': 'Tokens in 24 Stunden',
	'ai.usage.cost': 'Geschätzte Kosten diesen Monat',
	'ai.usage.of': '{used} von {limit}',
	'ai.usage.noLimit': '{used}, ohne Grenze',
	'ai.usage.calls': '{count} Aufrufe in 24 Stunden',
	'ai.usage.costNote':
		'Nur für Anbieter mit bekanntem Preis (Claude API, OpenRouter); bei anderen zählt nur die Tokengrenze.',
	'ai.feature.suggestions': 'Vorschläge aus dem Verlauf',
	'ai.feature.ask': 'Frage in eigenen Worten',
	'ai.feature.advice': 'Rat bei einem Eingriff',
	'ai.calls.title': 'Letzte Aufrufe',
	'ai.calls.text':
		'Jede Frage an das Modell steht hier, auch die abgelehnten. Aufbewahrt werden 90 Tage.',
	'ai.calls.empty': 'Noch keine Aufrufe.',
	'ai.calls.feature': 'Wofür',
	'ai.calls.when': 'Wann',
	'ai.calls.tokens': '{tokens} Tokens',
	'ai.calls.refresh': 'Aktualisieren',
	'ai.status.ok': 'Antwort',
	'ai.status.invalid': 'Format falsch',
	'ai.status.refused': 'Abgelehnt',
	'ai.status.truncated': 'Abgeschnitten',
	'ai.status.error': 'Fehler',
	'ai.status.limit': 'Grenze erreicht',
	'job.ai.purge_calls': 'KI-Protokoll aufräumen',
	'ai.settings.provider': 'Anbieter',
	'ai.settings.providerNone': 'Keiner',
	'ai.settings.providerOllama': 'Ollama (eigener Server)',
	'ai.settings.providerOllamaCloud': 'Ollama Cloud (Abo)',
	'ai.settings.providerAnthropic': 'Claude API (Anthropic)',
	'ai.settings.providerGemini': 'Google AI Studio (Gemini)',
	'ai.settings.providerDeepseek': 'DeepSeek',
	'ai.settings.providerMoonshot': 'Kimi (Moonshot AI)',
	'ai.settings.providerQwen': 'Qwen (Alibaba Cloud)',
	'ai.settings.providerZai': 'GLM (Z.ai)',
	'ai.settings.providerOpenrouter': 'OpenRouter (viele Modelle, ein Key)',
	'ai.settings.providerGroq': 'Groq',
	'ai.settings.providerMistral': 'Mistral AI',
	'ai.settings.providerXai': 'xAI (Grok)',
	'ai.settings.providerOpenai': 'OpenAI',
	'ai.settings.providerOpenaiCompatible': 'OpenAI-kompatibel (eigene Adresse)',
	'ai.settings.ollamaApiKeyHelp': 'Nur nötig, wenn Ollama hinter einem geschützten Proxy läuft.',
	'ai.settings.ollamaCloudApiKeyHelp':
		'API-Key deines Ollama-Kontos, anzulegen unter ollama.com/settings/keys. Der Test zeigt das verbleibende Guthaben im Abo.',
	'ai.settings.model': 'Modell',
	'ai.settings.cloudModelHelp':
		'Name wie auf ollama.com, zum Beispiel gpt-oss:120b (ohne den Zusatz -cloud).',
	'ai.settings.anthropicApiKeyHelp':
		'API-Key aus der Claude Console (platform.claude.com, Settings, API Keys). Abgerechnet wird pro Token.',
	'ai.settings.anthropicModelHelp':
		'Leer: claude-opus-5-5. claude-sonnet-5-5 kostet etwa die Hälfte.',
	'ai.settings.geminiApiKeyHelp':
		'API-Key aus Google AI Studio (aistudio.google.com/apikey). Ohne Abrechnung gilt die kostenlose Stufe mit wenigen Anfragen pro Minute und einem Tageskontingent je Modell; Filmarr wartet Limits pro Minute selbst ab.',
	'ai.settings.geminiModelHelp':
		'Leer: gemini-flash-latest, immer das neueste Flash-Modell. Ein Flash-Lite-Modell erlaubt in der kostenlosen Stufe mehr Anfragen, Pro-Modelle gibt es dort meist nicht. Gemini-2.5-Modelle gibt Google neuen Keys nicht mehr frei.',
	'ai.settings.fallbacks': 'Ersatz bei Fehlern',
	'ai.settings.fallbacksHelp':
		'Kann der Anbieter oben nicht antworten (kein Guthaben, Ratenlimit, Serverfehler, nicht erreichbar, Key abgelehnt), fragt Filmarr diese der Reihe nach. Jeder braucht unten seinen eigenen Key. Eine unbrauchbare Antwort (falsches Format) löst keinen Wechsel aus.',
	'ai.settings.deepseekApiKeyHelp':
		'API-Key von platform.deepseek.com/api_keys (Guthaben vorher aufladen). Der Test zeigt das Guthaben. Modell leer: deepseek-chat.',
	'ai.settings.moonshotApiKeyHelp':
		'API-Key von platform.moonshot.ai (Console, API Keys). Der Test zeigt das Guthaben.',
	'ai.settings.qwenApiKeyHelp':
		'API-Key aus Alibaba Cloud Model Studio (international, Singapur). Neue Konten bekommen ein Freikontingent.',
	'ai.settings.zaiApiKeyHelp': 'API-Key von z.ai (API Keys). Einige Flash-Modelle sind kostenlos.',
	'ai.settings.openrouterApiKeyHelp':
		'API-Key von openrouter.ai/settings/keys. Ein Key für Modelle vieler Anbieter; Modelle mit :free kosten nichts, haben aber enge Limits. Die Kosten jeder Antwort zählen zur Grenze pro Monat.',
	'ai.settings.openrouterModelHelp':
		'Name wie auf openrouter.ai, zum Beispiel deepseek/deepseek-chat oder ein Modell mit :free.',
	'ai.settings.groqApiKeyHelp':
		'API-Key von console.groq.com/keys. Sehr schnell, kostenlose Stufe mit Limits pro Minute und Tag.',
	'ai.settings.mistralApiKeyHelp':
		'API-Key von console.mistral.ai (API Keys). Die kostenlose Stufe „Experiment“ reicht zum Ausprobieren.',
	'ai.settings.xaiApiKeyHelp': 'API-Key von console.x.ai.',
	'ai.settings.openaiApiKeyHelp':
		'API-Key von platform.openai.com/api-keys. Abgerechnet wird pro Token.',
	'ai.settings.openaiCompatibleUrlHelp':
		'Adresse bis einschließlich /v1, etwa von LiteLLM, vLLM, LM Studio, Together oder Fireworks. Dahinter folgen /chat/completions und /models.',
	'ai.settings.openaiCompatibleApiKeyHelp': 'Leer lassen, wenn der Dienst keinen Key verlangt.',
	'ai.settings.maxTokensPerDay': 'Tokens in 24 Stunden höchstens',
	'ai.settings.maxTokensPerDayHelp':
		'Eingabe und Ausgabe aller KI-Aufrufe zusammen. Ist die Grenze erreicht, fragt Filmarr erst wieder, wenn ältere Aufrufe herausfallen. Leer: keine Grenze.',
	'ai.settings.maxCostPerMonth': 'Kosten pro Monat höchstens (USD)',
	'ai.settings.maxCostPerMonthHelp':
		'Geschätzt aus den Listenpreisen der Claude API, bei OpenRouter die gemeldeten Kosten. Andere Anbieter zählen nicht mit, dort begrenzt nur die Tokengrenze. Leer: keine Grenze.',
	'ai.settings.maxOutputTokens': 'Ausgabe-Tokens pro Antwort höchstens',
	'ai.settings.maxOutputTokensHelp':
		'Das Nachdenken des Modells zählt mit. Wird eine Antwort abgeschnitten, hier erhöhen.',

	'job.ai.advise': 'KI: Rat zu einem Eingriff',
	'job.ai.suggest': 'KI: Vorschläge erstellen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
