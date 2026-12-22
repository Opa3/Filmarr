import type de from './ai.de.ts';

const messages: Record<keyof typeof de, string> = {
	'ai.tab': 'AI',
	'ai.settings.title': 'AI',
	'ai.settings.description':
		'A language model can suggest titles and advise on interventions. It never changes anything itself: a person confirms every suggestion. Here are the provider, the keys and the limits; what the AI may do is switched on one by one in the areas of the pages. After the installation everything is off, and while no provider is chosen nothing goes to a model.',
	'ai.settings.fallback1': 'Fallback 1',
	'ai.settings.fallback2': 'Fallback 2',
	'ai.settings.fallback3': 'Fallback 3',
	'ai.settings.limits': 'Limits',
	'ai.settings.none': 'None',
	'ai.settings.test': 'Test provider',
	'ai.usage.title': 'Usage',
	'ai.usage.text': 'What the AI has used, against the limits above.',
	'ai.usage.none': 'No provider is set up yet. While none is chosen, nothing goes to a model.',
	'ai.usage.provider': 'Provider',
	'ai.usage.model': 'Model',
	'ai.usage.tokens': 'Tokens in 24 hours',
	'ai.usage.cost': 'Estimated cost this month',
	'ai.usage.of': '{used} of {limit}',
	'ai.usage.noLimit': '{used}, no limit',
	'ai.usage.calls': '{count} calls in 24 hours',
	'ai.usage.costNote':
		'Only for providers with a known price (Claude API, OpenRouter); for the others only the token limit counts.',
	'ai.feature.suggestions': 'Suggestions from the history',
	'ai.feature.ask': 'Question in own words',
	'ai.feature.advice': 'Advice on an intervention',
	'ai.calls.title': 'Latest calls',
	'ai.calls.text':
		'Every question to the model is listed here, the declined ones too. Kept for 90 days.',
	'ai.calls.empty': 'No calls yet.',
	'ai.calls.feature': 'What for',
	'ai.calls.when': 'When',
	'ai.calls.tokens': '{tokens} tokens',
	'ai.calls.refresh': 'Refresh',
	'ai.status.ok': 'Answer',
	'ai.status.invalid': 'Wrong format',
	'ai.status.refused': 'Declined',
	'ai.status.truncated': 'Cut off',
	'ai.status.error': 'Error',
	'ai.status.limit': 'Limit reached',
	'job.ai.purge_calls': 'Clear the AI log',
	'ai.settings.provider': 'Provider',
	'ai.settings.providerNone': 'None',
	'ai.settings.providerOllama': 'Ollama (own server)',
	'ai.settings.providerOllamaCloud': 'Ollama Cloud (subscription)',
	'ai.settings.providerAnthropic': 'Claude API (Anthropic)',
	'ai.settings.providerGemini': 'Google AI Studio (Gemini)',
	'ai.settings.providerDeepseek': 'DeepSeek',
	'ai.settings.providerMoonshot': 'Kimi (Moonshot AI)',
	'ai.settings.providerQwen': 'Qwen (Alibaba Cloud)',
	'ai.settings.providerZai': 'GLM (Z.ai)',
	'ai.settings.providerOpenrouter': 'OpenRouter (many models, one key)',
	'ai.settings.providerGroq': 'Groq',
	'ai.settings.providerMistral': 'Mistral AI',
	'ai.settings.providerXai': 'xAI (Grok)',
	'ai.settings.providerOpenai': 'OpenAI',
	'ai.settings.providerOpenaiCompatible': 'OpenAI-compatible (own address)',
	'ai.settings.ollamaApiKeyHelp': 'Only needed if Ollama runs behind a protected proxy.',
	'ai.settings.ollamaCloudApiKeyHelp':
		'API key of your Ollama account, created at ollama.com/settings/keys. The test shows the credit left in the plan.',
	'ai.settings.model': 'Model',
	'ai.settings.cloudModelHelp':
		'Name as on ollama.com, for example gpt-oss:120b (without the -cloud suffix).',
	'ai.settings.anthropicApiKeyHelp':
		'API key from the Claude Console (platform.claude.com, Settings, API Keys). Billed per token.',
	'ai.settings.anthropicModelHelp': 'Empty: claude-opus-5-5. claude-sonnet-5-5 costs about half.',
	'ai.settings.geminiApiKeyHelp':
		'API key from Google AI Studio (aistudio.google.com/apikey). Without billing the free tier applies: a few requests per minute and a daily quota per model; Filmarr waits out limits per minute by itself.',
	'ai.settings.geminiModelHelp':
		'Empty: gemini-flash-latest, always the newest Flash model. A Flash-Lite model allows more requests in the free tier, Pro models are mostly not part of it. Google no longer opens Gemini 2.5 models to new keys.',
	'ai.settings.fallbacks': 'Fallback on errors',
	'ai.settings.fallbacksHelp':
		'When the provider above cannot answer (no credit, rate limit, server error, not reachable, key rejected), Filmarr asks these in order. Each needs its own key below. An unusable answer (wrong format) does not switch.',
	'ai.settings.deepseekApiKeyHelp':
		'API key from platform.deepseek.com/api_keys (top up credit first). The test shows the balance. Empty model: deepseek-chat.',
	'ai.settings.moonshotApiKeyHelp':
		'API key from platform.moonshot.ai (Console, API Keys). The test shows the balance.',
	'ai.settings.qwenApiKeyHelp':
		'API key from Alibaba Cloud Model Studio (international, Singapore). New accounts get a free quota.',
	'ai.settings.zaiApiKeyHelp': 'API key from z.ai (API Keys). Some Flash models are free.',
	'ai.settings.openrouterApiKeyHelp':
		'API key from openrouter.ai/settings/keys. One key for models of many providers; models with :free cost nothing but have tight limits. The cost of each answer counts toward the monthly limit.',
	'ai.settings.openrouterModelHelp':
		'Name as on openrouter.ai, for example deepseek/deepseek-chat or a model with :free.',
	'ai.settings.groqApiKeyHelp':
		'API key from console.groq.com/keys. Very fast, free tier with limits per minute and day.',
	'ai.settings.mistralApiKeyHelp':
		'API key from console.mistral.ai (API Keys). The free "Experiment" tier is enough to try it.',
	'ai.settings.xaiApiKeyHelp': 'API key from console.x.ai.',
	'ai.settings.openaiApiKeyHelp': 'API key from platform.openai.com/api-keys. Billed per token.',
	'ai.settings.openaiCompatibleUrlHelp':
		'Address up to and including /v1, e.g. of LiteLLM, vLLM, LM Studio, Together or Fireworks. /chat/completions and /models follow it.',
	'ai.settings.openaiCompatibleApiKeyHelp': 'Leave empty when the service needs no key.',
	'ai.settings.maxTokensPerDay': 'Tokens in 24 hours at most',
	'ai.settings.maxTokensPerDayHelp':
		'Input and output of all AI calls together. Once reached, Filmarr asks again only when older calls drop out. Empty: no limit.',
	'ai.settings.maxCostPerMonth': 'Cost per month at most (USD)',
	'ai.settings.maxCostPerMonthHelp':
		'Estimated from the Claude API list prices, for OpenRouter the reported cost. Other providers are not counted, only the token limit applies there. Empty: no limit.',
	'ai.settings.maxOutputTokens': 'Output tokens per answer at most',
	'ai.settings.maxOutputTokensHelp':
		"The model's thinking counts too. Raise it when an answer gets cut off.",

	'job.ai.advise': 'AI: advice on an intervention',
	'job.ai.suggest': 'AI: make suggestions'
};

export default messages;
