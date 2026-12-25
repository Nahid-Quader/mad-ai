package com.madai.diagnostics;

import android.content.Context;
import android.speech.tts.TextToSpeech;
import java.util.Locale;

/** Reads answers aloud with the phone's own voices (free). */
class Speaker {
    private final TextToSpeech tts;
    private volatile boolean ready;

    Speaker(Context context) {
        tts = new TextToSpeech(context, status -> ready = status == TextToSpeech.SUCCESS);
    }

    private boolean has(String language) {
        return ready && tts.isLanguageAvailable(Locale.forLanguageTag(language)) >= TextToSpeech.LANG_AVAILABLE;
    }

    /** The languages this phone can read, for example "bn-BD,en-US". */
    String languages() {
        return (has("bn-BD") ? "bn-BD," : "") + (has("en-US") ? "en-US" : "");
    }

    void speak(String text, String language) {
        if (!ready) return;
        tts.setLanguage(Locale.forLanguageTag(language));
        tts.speak(text, TextToSpeech.QUEUE_ADD, null, "madai");
    }

    void stop() { if (ready) tts.stop(); }

    boolean speaking() { return ready && tts.isSpeaking(); }

    void destroy() { tts.shutdown(); }
}
