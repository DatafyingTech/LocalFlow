#include "Rules.h"
#define PY_SSIZE_T_CLEAN
#include <Python/Python.h>

static RulesHost host;
static PyObject *call;   // iphone.call

// MARK: what Python can call. The model works without Python's lock, so that the recording is listened to meanwhile.

static PyObject *transcribe(PyObject *self, PyObject *arg) {
    Py_buffer in;
    if (PyObject_GetBuffer(arg, &in, PyBUF_SIMPLE)) return NULL;
    char *text;
    Py_BEGIN_ALLOW_THREADS
    text = host.transcribe(in.buf, (int32_t)(in.len / sizeof(float)));
    Py_END_ALLOW_THREADS
    PyBuffer_Release(&in);
    if (!text) return PyErr_Format(PyExc_RuntimeError, "the speech model did not work");
    PyObject *out = PyUnicode_DecodeUTF8(text, strlen(text), "replace");
    free(text);
    return out;
}

static PyObject *voice(PyObject *self, PyObject *arg) {
    Py_buffer in;
    if (PyObject_GetBuffer(arg, &in, PyBUF_SIMPLE)) return NULL;
    int32_t frames = (int32_t)(in.len / sizeof(float) / 512);
    PyObject *out = PyBytes_FromStringAndSize(NULL, frames * sizeof(float));
    bool worked = false;
    if (out) {
        float *to = (float *)PyBytes_AS_STRING(out);
        Py_BEGIN_ALLOW_THREADS
        worked = host.voice(in.buf, frames, to);
        Py_END_ALLOW_THREADS
    }
    PyBuffer_Release(&in);
    if (out && !worked) {
        Py_DECREF(out);
        return PyErr_Format(PyExc_RuntimeError, "the voice detector did not work");
    }
    return out;
}

static PyObject *since(PyObject *self, PyObject *args) {
    long long recording, first;
    if (!PyArg_ParseTuple(args, "LL", &recording, &first)) return NULL;
    size_t bytes = 0;
    void *samples;
    Py_BEGIN_ALLOW_THREADS
    samples = host.since(recording, first, &bytes);
    Py_END_ALLOW_THREADS
    PyObject *out = PyBytes_FromStringAndSize(samples, samples ? (Py_ssize_t)bytes : 0);
    free(samples);
    return out;
}

static PyMethodDef methods[] = {
    {"transcribe", transcribe, METH_O, NULL}, {"voice", voice, METH_O, NULL}, {"since", since, METH_VARARGS, NULL}, {NULL}};
static PyModuleDef definition = {PyModuleDef_HEAD_INIT, "_localflow", NULL, 0, methods};
static PyObject *module(void) { return PyModule_Create(&definition); }

// MARK: what the app can call

/// The exception under way, as text.
static char *problem(void) {
    char *out = NULL;
    PyObject *e = PyErr_GetRaisedException();
    PyObject *text = e ? PyUnicode_FromFormat("%s: %S", Py_TYPE(e)->tp_name, e) : NULL;
    const char *utf8 = text ? PyUnicode_AsUTF8(text) : NULL;
    out = strdup(utf8 ? utf8 : "unknown error");
    Py_XDECREF(text);
    Py_XDECREF(e);
    PyErr_Clear();
    return out;
}

char *rules_start(const char *executable, const char *folder, RulesHost with) {
    host = with;
    PyImport_AppendInittab("_localflow", module);
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.site_import = 0;
    config.write_bytecode = 0;
    config.install_signal_handlers = 0;
    config.module_search_paths_set = 1;
    PyStatus status = PyConfig_SetBytesString(&config, &config.executable, executable);   // the frameworks are found beside it
    if (!PyStatus_Exception(status)) status = PyConfig_SetBytesString(&config, &config.home, folder);
    const char *parts[] = {"lib/python3.14", "lib/python3.14/lib-dynload", "packages", "app"};
    for (int i = 0; i < 4 && !PyStatus_Exception(status); i++) {
        char path[4096];
        snprintf(path, sizeof path, "%s/%s", folder, parts[i]);
        wchar_t *wide = Py_DecodeLocale(path, NULL);
        status = wide ? PyWideStringList_Append(&config.module_search_paths, wide) : PyStatus_NoMemory();
        PyMem_RawFree(wide);
    }
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) return strdup(status.err_msg ? status.err_msg : "Python did not start");
    PyObject *iphone = PyImport_ImportModule("iphone");
    call = iphone ? PyObject_GetAttrString(iphone, "call") : NULL;
    char *error = call ? NULL : problem();
    Py_XDECREF(iphone);
    PyEval_SaveThread();   // from here on every thread asks for Python's lock when it needs it
    return error;
}

char *rules_call(const char *function, const char *arguments, char **error) {
    *error = NULL;
    if (!call) {
        *error = strdup("Python did not start");
        return NULL;
    }
    char *out = NULL;
    PyGILState_STATE state = PyGILState_Ensure();
    PyObject *answer = PyObject_CallFunction(call, "ss", function, arguments);
    const char *text = answer ? PyUnicode_AsUTF8(answer) : NULL;
    if (text) out = strdup(text);
    else *error = problem();
    Py_XDECREF(answer);
    PyGILState_Release(state);
    return out;
}
