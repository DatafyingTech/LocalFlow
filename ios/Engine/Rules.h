#ifndef RULES_H
#define RULES_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/// What Python asks of the app. Called from Python's threads, while other Python code may run.
typedef struct {
    /// The text of those samples as JSON, see `iphone.py`; from malloc, NULL when it failed.
    char *_Nullable (*_Nonnull transcribe)(const float *_Nonnull samples, int32_t count);
    /// How sure the detector is of a voice in each 512 samples; false when it failed.
    bool (*_Nonnull voice)(const float *_Nonnull samples, int32_t frames, float *_Nonnull out);
    /// The 16-bit samples of a recording from the `first`th on; from malloc, NULL when there are none.
    void *_Nullable (*_Nonnull since)(int64_t recording, int64_t first, size_t *_Nonnull bytes);
} RulesHost;

/// Starts Python with the files in `folder` (see embed_python.sh). Once per process. NULL, or why it failed (from malloc).
char *_Nullable rules_start(const char *_Nonnull executable, const char *_Nonnull folder, RulesHost host);

/// Calls a function of `iphone.py`; `arguments` is a JSON list. Its answer, or NULL and the `error`; both from malloc.
/// From any thread with a stack of some megabytes.
char *_Nullable rules_call(const char *_Nonnull function, const char *_Nonnull arguments, char *_Nullable *_Nonnull error);

#endif
