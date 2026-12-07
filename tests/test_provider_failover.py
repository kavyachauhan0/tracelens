"""Groq -> Gemini routing regressions. Injected providers; no real keys or network."""
import asyncio,json
from pathlib import Path
import pytest
from pydantic import BaseModel
from app.config import Settings
from app.llm_client import LLMClient,StructuredOutputError
from app.llm_providers import LLMProvider,LLMProviderError,_find_first_json_object
from app.provider_health import _cooldowns
from app.agent_engine import AgentLoop,Planner
from app.critic import Critic
from app.data import DatasetStore
from app.tools import ToolContext,build_default_registry

@pytest.fixture(autouse=True)
def clean_health():
    _cooldowns.clear()
    yield
    _cooldowns.clear()

class Greeting(BaseModel):
    message:str

class Provider(LLMProvider):
    def __init__(self,name,error=None,invalid=0):
        self.name,self.error,self.invalid=name,error,invalid
        self.calls=[]
    async def complete_json(self,**kwargs):
        self.calls.append(kwargs['schema_name'])
        if self.error:raise self.error
        if self.invalid:
            self.invalid-=1
            return '{"wrong":true}'
        if kwargs['schema_name']=='AnalysisChoice':return '{"action":"finish","reason":"Enough baseline"}'
        if kwargs['schema_name']=='CriticResponse':
            batch=_find_first_json_object(kwargs['user_prompt'],required_key='claims')
            return json.dumps({'reviews':[{'claim_id':item['claim']['id'],'verdict':'accept','reason':'Checked computed data'} for item in batch['claims']]})
        return '{"message":"ok"}'

def settings(tmp_path,**overrides):
    values=dict(_env_file=None,llm_provider='groq',groq_api_key='unused',gemini_api_key='unused',cache_enabled=False,
                trace_dir=tmp_path/'traces',sandbox_dir=tmp_path/'sandbox',llm_max_retries=1)
    values.update(overrides)
    return Settings(**values)

async def run_roles(tmp_path,primary,fallback):
    config=settings(tmp_path)
    client=LLMClient(config,primary=primary,fallback=fallback)
    critic=Critic(LLMClient(config,primary=primary,fallback=fallback,metrics=client.metrics))
    store=DatasetStore();store.load_csv('d',Path('sample_data/student_grades.csv'))
    try:
        final=[e async for e in AgentLoop(Planner(client),build_default_registry(),config,critic=critic).run('d','How are study hours and attendance associated with scores?',ToolContext(store,config))][-1]
        return final
    finally:store.con.close()

async def test_healthy_primary_uses_groq_for_both_roles(tmp_path):
    groq,gemini=Provider('groq'),Provider('gemini')
    final=await run_roles(tmp_path,groq,gemini)
    assert final['report']['ai_usage']=={'investigator':'groq','critic':'groq'}
    assert final['metrics']['by_provider']=={'groq':2} and gemini.calls==[]
    assert final['report']['ai_status']=='reviewed'

@pytest.mark.parametrize('category',['rate_limited','daily_quota_exhausted','authentication_error','provider_error'])
async def test_failed_primary_switches_both_roles_within_shared_budget(tmp_path,category):
    groq=Provider('groq',LLMProviderError('Injected',retryable=False,category=category))
    gemini=Provider('gemini')
    final=await run_roles(tmp_path,groq,gemini)
    assert final['report']['ai_usage']=={'investigator':'gemini','critic':'gemini'}
    assert final['report']['ai_status']=='reviewed'
    assert final['metrics']['by_provider']=={'groq':1,'gemini':2}
    assert final['metrics']['llm_calls']==3 and len(groq.calls)==1
    assert '72.84' in final['report']['answer']

async def test_both_providers_down_preserve_answer_and_cool_down(tmp_path):
    groq=Provider('groq',LLMProviderError('Injected',retryable=False))
    gemini=Provider('gemini',LLMProviderError('Injected',retryable=False))
    first=await run_roles(tmp_path,groq,gemini)
    second=await run_roles(tmp_path,groq,gemini)
    assert first['metrics']['llm_calls']==2 and second['metrics']['llm_calls']==0
    assert first['report']['ai_usage']=={} and second['report']['ai_usage']=={}
    assert '72.84' in first['report']['answer'] and first['report']['answer']==second['report']['answer']

async def test_unconfigured_primary_uses_secondary_without_a_fake_attempt(tmp_path,monkeypatch):
    gemini=Provider('gemini')
    def build(name,config):
        if name=='groq':raise LLMProviderError('Not configured',retryable=False)
        return gemini
    monkeypatch.setattr('app.llm_client._build_provider',build)
    client=LLMClient(settings(tmp_path,groq_api_key=None))
    result=await client.get_structured(system_prompt='',user_prompt='',schema=Greeting)
    assert result.message=='ok' and client.last_provider=='gemini'
    assert client.metrics['by_provider']=={'gemini':1}

async def test_timeout_switches_to_gemini(tmp_path):
    class Slow(Provider):
        async def complete_json(self,**kwargs):
            self.calls.append(kwargs['schema_name']);await asyncio.sleep(.05)
    groq,gemini=Slow('groq'),Provider('gemini')
    client=LLMClient(settings(tmp_path,llm_request_timeout_seconds=.01),primary=groq,fallback=gemini)
    assert (await client.get_structured(system_prompt='',user_prompt='',schema=Greeting)).message=='ok'
    assert client.last_provider=='gemini' and client.metrics['llm_calls']==2

async def test_fallback_and_json_repair_share_request_budget(tmp_path):
    groq=Provider('groq',LLMProviderError('Injected',retryable=False))
    gemini=Provider('gemini',invalid=1)
    client=LLMClient(settings(tmp_path),primary=groq,fallback=gemini)
    assert (await client.get_structured(system_prompt='',user_prompt='',schema=Greeting)).message=='ok'
    assert client.metrics['llm_calls']==3 and len(groq.calls)==1
    assert client.metrics['validated_responses']==[{'schema':'Greeting','provider':'gemini'}]

async def test_budget_prevents_an_unbounded_fallback_repair(tmp_path):
    client=LLMClient(settings(tmp_path,max_llm_calls=2),primary=Provider('groq',LLMProviderError('Injected',retryable=False)),fallback=Provider('gemini',invalid=9))
    with pytest.raises(StructuredOutputError):await client.get_structured(system_prompt='',user_prompt='',schema=Greeting)
    assert client.metrics['llm_calls']==2

def test_disabled_fallback_does_not_construct_gemini(tmp_path,monkeypatch):
    names=[]
    def build(name,config):names.append(name);return Provider(name)
    monkeypatch.setattr('app.llm_client._build_provider',build)
    client=LLMClient(settings(tmp_path,gemini_fallback_enabled=False))
    assert names==['groq'] and client.fallback is None

async def test_gemini_request_is_bounded_and_counts_thinking_tokens():
    from types import SimpleNamespace
    from app.llm_providers import GeminiProvider
    from google.genai import types
    def generate(**kwargs):
        config=types.GenerateContentConfig.model_validate(kwargs['config'])
        assert config.max_output_tokens==2048
        assert str(config.thinking_config.thinking_level).lower().endswith('low')
        return SimpleNamespace(text='{"message":"ok"}',usage_metadata=SimpleNamespace(prompt_token_count=10,candidates_token_count=4,thoughts_token_count=3))
    provider=GeminiProvider.__new__(GeminiProvider)
    provider._model='gemini-3-flash-preview'
    provider._client=SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    await provider.complete_json(system_prompt='',user_prompt='',json_schema=Greeting.model_json_schema(),schema_name='Greeting')
    assert provider.last_usage=={'input_tokens':10,'output_tokens':7}


async def test_gemini_has_a_separate_bounded_deadline(tmp_path):
    class Delayed(Provider):
        async def complete_json(self,**kwargs):
            await asyncio.sleep(.03)
            return await super().complete_json(**kwargs)
    client=LLMClient(settings(tmp_path,llm_request_timeout_seconds=.01,gemini_request_timeout_seconds=.1),primary=Provider('groq',LLMProviderError('Injected',retryable=False)),fallback=Delayed('gemini'))
    result=await client.get_structured(system_prompt='',user_prompt='',schema=Greeting)
    assert result.message=='ok' and client.last_provider=='gemini'
    assert client.metrics['llm_calls']==2


@pytest.mark.parametrize('fail,expected_exit', [(False, 0), (True, 1)])
async def test_required_live_ai_check_distinguishes_success_from_local_answer(tmp_path, monkeypatch, fail, expected_exit):
    from types import SimpleNamespace
    from scripts import check_live
    config = settings(tmp_path)
    provider = Provider('groq', LLMProviderError('Injected', retryable=False) if fail else None)
    def configured(**kwargs):
        assert kwargs['cache_enabled'] is False
        return config.model_copy(update=kwargs)
    monkeypatch.setattr(check_live, 'Settings', configured)
    monkeypatch.setattr('app.llm_client._build_provider', lambda name, config: provider)
    args = SimpleNamespace(allow_network=True, output=str(tmp_path/'live'), provider='groq', require_ai=True,
        dataset=Path('sample_data/student_grades.csv'), question='What is the average score?')
    assert await check_live.check(args) == expected_exit
    saved = json.loads((tmp_path/'live'/'summary.json').read_text())
    assert saved['ai_verified'] is not fail
    assert '69.42' in saved['report']['answer']
