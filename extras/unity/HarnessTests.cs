using System.IO;
using UnityEditor;
using UnityEditor.TestTools.TestRunner.Api;
using UnityEngine;

namespace HarnessKit.EditorTools
{
    // The harness runs a task's tests in the Editor that is already open (harness/lib/checks.py, live_tests), instead
    // of starting a second Unity for every check. Same filter as the command line
    // (-testPlatform, -assemblyNames, -testCategory, -testFilter become Filter.assemblyNames, categoryNames,
    // groupNames) and the same NUnit result file, written when the run finishes; the harness waits for that file.
    // Started with: unity command script eval 'return HarnessKit.EditorTools.HarnessTests.Run(...);'
    [InitializeOnLoad]
    public static class HarnessTests
    {
        const string PathKey = "harness.tests.result", LogKey = "harness.tests.log";

        static HarnessTests()
        {
            ScriptableObject.CreateInstance<TestRunnerApi>().RegisterCallbacks(new Callbacks());
        }

        public static bool Busy => !string.IsNullOrEmpty(SessionState.GetString(PathKey, ""));

        // lists are separated by ';' (empty: no filter of that kind). Returns "started", or why not.
        public static string Run(string platform, string assemblies, string categories, string groups, string resultPath, string logPath)
        {
            if (EditorApplication.isCompiling) return "compiling";
            if (EditorUtility.scriptCompilationFailed) return "compile-errors";
            if (EditorApplication.isPlayingOrWillChangePlaymode) return "playing";
            if (Busy) return "busy";
            if (File.Exists(resultPath)) File.Delete(resultPath);
            SessionState.SetString(PathKey, resultPath);
            SessionState.SetString(LogKey, logPath ?? "");
            if (!string.IsNullOrEmpty(logPath)) File.WriteAllText(logPath, "");
            var filter = new Filter
            {
                testMode = platform.ToLowerInvariant() == "editmode" ? TestMode.EditMode : TestMode.PlayMode,
                assemblyNames = Split(assemblies), categoryNames = Split(categories), groupNames = Split(groups),
            };
            ScriptableObject.CreateInstance<TestRunnerApi>().Execute(new ExecutionSettings(filter));
            return "started";
        }

        // A run that never finished (the harness gave up on it): forget it, leave Play mode.
        public static string Reset()
        {
            SessionState.EraseString(PathKey);
            if (EditorApplication.isPlaying) EditorApplication.isPlaying = false;
            return "reset";
        }

        static string[] Split(string list) => string.IsNullOrEmpty(list) ? null : list.Split(';');

        sealed class Callbacks : ICallbacks
        {
            public void RunStarted(ITestAdaptor tests) { }
            public void TestStarted(ITestAdaptor test) { }

            // One line per finished test, so a run that hangs shows where.
            public void TestFinished(ITestResultAdaptor r)
            {
                var log = SessionState.GetString(LogKey, "");
                if (r.Test.IsSuite || string.IsNullOrEmpty(log)) return;
                try { File.AppendAllText(log, $"{r.TestStatus} {r.Test.FullName} {r.Duration:F1}s{(r.TestStatus == TestStatus.Failed ? " :: " + (r.Message ?? "").Replace('\n', ' ') : "")}\n"); } catch { }
            }

            public void RunFinished(ITestResultAdaptor result)
            {
                var path = SessionState.GetString(PathKey, "");
                if (string.IsNullOrEmpty(path)) return;   // not the harness's run (the Test Runner window, lt.sh)
                SessionState.EraseString(PathKey);
                var tmp = path + ".tmp";
                TestRunnerApi.SaveResultToFile(result, tmp);
                if (File.Exists(path)) File.Delete(path);
                File.Move(tmp, path);   // whole file at once: the harness never reads half of it
            }
        }
    }
}
