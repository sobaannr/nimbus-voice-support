import asyncio
import importlib.util
import pytest

pytestmark=pytest.mark.skipif(importlib.util.find_spec('livekit') is None,reason='Install voice extra for SDK checks')


def test_real_livekit_agent_tool_schema_and_session_configuration(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','fake-test-key')
    from support.voice.agent import SupportVoiceAgent, realtime_model
    from livekit.agents import AgentSession, TurnHandlingOptions, llm
    from support.voice import store
    from support.voice.models import StartCall
    s,_=store.create(StartCall(customer_id='cus_ada',consent=True),'sdk-session-key')
    async def check():
        agent=SupportVoiceAgent(s['id'],0,llm.ChatContext())
        names={tool.__name__ for tool in agent.tools}
        assert names=={'search_support_policy','read_customer','read_order','offer_human','escalation_status'}
        assert not any('refund' in name or 'confirm' in name for name in names)
        model=realtime_model()
        session=AgentSession(llm=model,vad=None,turn_handling=TurnHandlingOptions(turn_detection='realtime_llm',preemptive_generation={'enabled':False},interruption={'enabled':True,'mode':'vad'}))
        assert session is not None
        assert model.capabilities.user_transcription
        await model.aclose()
    asyncio.run(check())
