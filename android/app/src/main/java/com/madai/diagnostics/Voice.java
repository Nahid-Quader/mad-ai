package com.madai.diagnostics;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.RecognitionService;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.ArrayList;
import java.util.List;

/**
 * Speech to text by the phone (free). Words are shown while the person is still speaking. After a
 * short pause Android stops by itself; app.js then starts it again until 🎤 is tapped.
 */
class Voice implements RecognitionListener {
    interface Listener { void onVoice(String kind, String value); }

    // Google's services know Bangla; the one some phone makers set as standard often does not.
    // Newer phones have the first ("Speech Recognition & Synthesis"), older ones the second (Google app).
    private static final String[] GOOGLE = {"com.google.android.tts", "com.google.android.googlequicksearchbox"};
    private final Activity activity;
    private final Listener listener;
    private SpeechRecognizer recognizer;
    private List<ComponentName> services;  // best first; null = the phone's standard one
    private int service;                   // the one in use
    private boolean worked;                // it has listened at least once
    private boolean wanted;                // 🎤 is still on
    private String language;

    Voice(Activity activity, Listener listener) {
        this.activity = activity;
        this.listener = listener;
    }

    void start(String language) {
        this.language = language;
        wanted = true;
        if (!SpeechRecognizer.isRecognitionAvailable(activity)) {
            listener.onVoice("error", "service-not-allowed");
            listener.onVoice("end", "");
            return;
        }
        if (recognizer == null) {
            if (services == null) services = findServices();
            recognizer = SpeechRecognizer.createSpeechRecognizer(activity, services.get(service));
            recognizer.setRecognitionListener(this);
        } else {
            recognizer.cancel();
        }
        recognizer.startListening(new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, language)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, language)
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                .putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, activity.getPackageName())
                // Technicians stop to think: wait longer before calling it the end (some phones ignore this).
                .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 4000L)
                .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 4000L));
    }

    void stop() { wanted = false; if (recognizer != null) recognizer.stopListening(); }

    void cancel() { wanted = false; if (recognizer != null) recognizer.cancel(); }

    void destroy() {
        if (recognizer != null) recognizer.destroy();
        recognizer = null;
    }

    private List<ComponentName> findServices() {
        List<ComponentName> found = new ArrayList<>();
        for (String google : GOOGLE) {
            Intent query = new Intent(RecognitionService.SERVICE_INTERFACE).setPackage(google);
            for (ResolveInfo r : activity.getPackageManager().queryIntentServices(query, 0)) {
                found.add(new ComponentName(google, r.serviceInfo.name));
            }
        }
        found.add(null);
        return found;
    }

    private void words(Bundle results) {
        List<String> said = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if (said != null && !said.isEmpty() && !said.get(0).isEmpty()) listener.onVoice("words", said.get(0));
    }

    @Override public void onReadyForSpeech(Bundle params) { worked = true; listener.onVoice("start", ""); }
    @Override public void onPartialResults(Bundle results) { words(results); }
    @Override public void onResults(Bundle results) { words(results); listener.onVoice("end", ""); }

    @Override public void onError(int error) {
        boolean notThisOne = error == 12 || error == 13 || (error == SpeechRecognizer.ERROR_CLIENT && !worked);
        if (notThisOne && wanted && service + 1 < services.size()) {  // cannot do it (no Bangla, too old): try the next
            service++;
            worked = false;
            destroy();
            start(language);
            return;
        }
        String name;
        switch (error) {  // the browser's names, which app.js already explains
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT: name = "no-speech"; break;
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT: name = "network"; break;
            case SpeechRecognizer.ERROR_AUDIO: name = "audio-capture"; break;
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS: name = "not-allowed"; break;
            case 12: case 13: name = "language-not-supported"; break;  // Android 12+: LANGUAGE_NOT_SUPPORTED, _UNAVAILABLE
            default: name = "code " + error;
        }
        listener.onVoice("error", name);
        listener.onVoice("end", "");
    }

    @Override public void onBeginningOfSpeech() { }
    @Override public void onRmsChanged(float level) { }
    @Override public void onBufferReceived(byte[] buffer) { }
    @Override public void onEndOfSpeech() { }
    @Override public void onEvent(int type, Bundle params) { }
}
