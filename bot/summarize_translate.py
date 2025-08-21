
# Пересказ (sumy) + перевод (Argos Translate) на русский язык
from sumy.parsers.plaintext import PlaintextParser
from sumy.nlp.tokenizers import Tokenizer
from sumy.summarizers.text_rank import TextRankSummarizer
from sumy.nlp.stemmers import Stemmer
from sumy.utils import get_stop_words

def summarize(text, sentences=3, language="english"):
    try:
        parser = PlaintextParser.from_string(text, Tokenizer(language))
        summarizer = TextRankSummarizer(Stemmer(language))
        summarizer.stop_words = get_stop_words(language)
        sents = summarizer(parser.document, sentences)
        return " ".join(str(s) for s in sents) or text[:800]
    except Exception:
        return text[:800]

def translate_to_ru(text):
    try:
        import argostranslate.package, argostranslate.translate
        # Проверяем, установлен ли en->ru
        installed = argostranslate.translate.get_installed_languages()
        langs = {l.code: l for l in installed}
        if "en" in langs and "ru" in langs:
            return argostranslate.translate.translate(text, "en", "ru")
        else:
            # если нет пакета — возвращаем исходный текст (для русских он и так ок)
            return text
    except Exception:
        return text

def detect_lang(text):
    # простой детектор: если много кириллицы — считаем русский
    import re
    cyr = len(re.findall(r"[А-Яа-яЁё]", text))
    return "russian" if cyr > len(text)/5 else "english"

def smart_summarize_ru(text):
    lang = detect_lang(text)
    if lang == "russian":
        s = summarize(text, sentences=3, language="russian")
        return s
    else:
        s = summarize(text, sentences=3, language="english")
        ru = translate_to_ru(s)
        return ru
