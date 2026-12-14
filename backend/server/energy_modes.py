"""Plain statements of how an assistant answer was produced, so the interface never implies more than happened."""
MODES = {
    'local_retrieval': ('由固定模板根据已保存的计划快照和知识库工具结果生成，未使用语言模型。',
                        'Produced by a fixed template from the saved plan snapshot and the knowledge-base tool results; no language model was used.'),
    'llm_tools': ('由已配置的语言模型根据追踪中列出的工具结果撰写。',
                  'Written by the configured language model from the tool results listed in the trace.'),
    'fallback': ('语言模型不可用或其回答被拒绝，已改用固定模板回答。',
                 'The language model was unavailable or its answer was rejected; this is the fixed-template answer.'),
}


def mode_description(mode):
    """{zh, en} for a known answer mode, otherwise None."""
    found = MODES.get(mode)
    return {'zh': found[0], 'en': found[1]} if found else None
