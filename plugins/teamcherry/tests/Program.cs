using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using GameTranslator;

// run.py answers "official" entries from a table and every other text by replacing each English word with 나.
// It starts and connects the server when this program asks for it on standard output.
internal static class Program
{
    private static readonly FakeScreen Screen = new();
    private static Translations _translations = null!;

    private static void Main(string[] args)
    {
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        _translations = new Translations(Screen, "ko", int.Parse(args[0]), TimeSpan.FromMilliseconds(100));

        // The app is not running.
        var first = new Element();
        var watch = Stopwatch.StartNew();
        Set(first, Entry("Bone Bottom"));
        Check(watch.ElapsedMilliseconds < 50, "showing a text does not wait for the app");
        Wait(() => Screen.Messages.Count > 0, 10_000, "a message about the missing app");
        Pump(500);
        Check(first.Text == "Bone Bottom", "the original stays while the app is not running");

        // The app runs, but no game is picked: requests are held and then answered with 503.
        Tell("start");
        Pump(1500);
        Check(first.Text == "Bone Bottom", "the original stays while no game is picked");
        Check(Screen.Messages.Count == 1, "one message for all failed requests");

        Tell("connect");
        Wait(() => first.Text == "뼈바닥", 5000, "the text on screen is updated");
        Check(Screen.Messages.Any(message => message.Contains("connected")), "the connection is reported");
        var second = new Element();
        Set(second, "Bone Bottom");
        Check(second.Text == "뼈바닥", "a known text is translated at once");

        // Only one request at a time: the slow one runs while the others arrive.
        Element slow = new(), old = new(), same = new(), hidden = new() { Visible = false }, newest = new();
        Set(slow, Entry("slow"));
        Pump(50);
        Set(old, Entry("An old entry"));
        Set(same, "An old entry");
        Set(hidden, Entry("Out"));
        Set(newest, Entry("New entry"));
        Screen.Writes.Clear();
        Wait(() => hidden.Text != "Out", 5000, "hidden texts");
        Check(Screen.Writes.SequenceEqual(["나", "나 나", "나 나 나", "나 나 나", "나"]), "shortest visible first, hidden last");
        Check(old.Text == "나 나 나" && same.Text == old.Text && newest.Text == "나 나", "all elements are updated");

        // Texts that do not come from the language files: key names, numbers, translations read back from the screen.
        foreach (string other in new[] { "Space", "3/10", "", "뼈바닥", "나 나 나" })
        {
            var element = new Element();
            Set(element, other);
            Pump(50);
            Check(element.Text == other, $"left alone: {other}");
        }

        // How the game changes entries before it shows them.
        Entry("First line<br>second line");
        Entry("Use {0}?");
        Entry("Flea Brew");
        Entry("The");
        Entry("Marrow");
        Entry("A quest.<page>Its end.");
        ShowsAs("First line\nsecond line", "첫 줄\n둘째 줄");
        ShowsAs("First line second line", "첫 줄 둘째 줄");
        ShowsAs("Use Flea Brew?", "벼룩주 사용?");
        ShowsAs("Flea Brew\r\n\r\nMarrow\r\n", "벼룩주\r\n\r\n골수\r\n");
        ShowsAs("Flea Brew\r\n<alpha=#55>• <s>Marrow</s><alpha=#FF>", "벼룩주\r\n<alpha=#55>• <s>골수</s><alpha=#FF>");
        ShowsAs("The", "");
        ShowsAs("A quest.\nIts end.", "임무.\n그 끝.");
        ShowsAs("Flea Brew for everyone", "나 나 나 나");

        // An entry the game reads again counts as new.
        for (int i = 0; i < 260; i++)
        {
            Entry(i == 250 ? "Marrow" : $"other {(char)('a' + i / 26)}{(char)('a' + i % 26)}");
        }
        ShowsAs("Marrow 12", "골수 12");

        // Conversations are asked for as a whole, and page by page only when that fails.
        const string conversation = "<hpage>Who are you?<page=S>A bug.<page>Bye.";
        ShowsAs(Entry(conversation), "<hpage>누구?<page=S>벌레.<page>안녕.");
        ShowsAs(Entry("<page>long talk<hpage>I see"), "<page>나 나<hpage>나 나");

        // Answers that cannot be used.
        KeepsOriginal("Take {0} now");
        KeepsOriginal("undrawable");
        KeepsOriginal("same");

        // An element that shows something else by now is not touched.
        var moved = new Element();
        Set(moved, Entry("slow again"));
        Pump(20);
        moved.Text = "12";
        Pump(700);
        Check(moved.Text == "12", "a text that changed meanwhile stays");

        // One text the app cannot answer.
        var broken = new Element();
        Set(broken, Entry("broken"));
        foreach (string next in new[] { "after a", "after b", "after c" })
        {
            ShowsAs(Entry(next), "나 나");
            Pump(400);
        }
        Check(Screen.Messages.Any(message => message.Contains("failed three times")), "giving up on one text");
        Check(broken.Text == "broken", "it stays as it was");

        // A list of 200 names with official translations.
        Element[] list = Enumerable.Range(0, 200).Select(_ => new Element()).ToArray();
        for (int i = 0; i < list.Length; i++)
        {
            Set(list[i], Entry($"official {(char)('a' + i / 26)}{(char)('a' + i % 26)}"));
        }
        watch.Restart();
        Wait(() => list.All(element => element.Text!.StartsWith("공식")), 10_000, "the list");
        Console.WriteLine($"200 official texts in {watch.ElapsedMilliseconds} ms, runtime {Environment.Version}");
        Tell("done");
    }

    private static string Entry(string text)
    {
        _translations.AddEntry(text);
        return text;
    }

    private static void Set(Element element, string text) => element.Text = _translations.Show(element, text);

    private static void ShowsAs(string text, string expected)
    {
        var element = new Element();
        Set(element, text);
        Wait(() => element.Text == expected, 5000, $"{text} -> {expected}, not {element.Text}");
        var again = new Element();
        Set(again, text);
        Check(again.Text == expected, $"known at once: {text}");
    }

    private static void KeepsOriginal(string text)
    {
        var element = new Element();
        Set(element, Entry(text));
        Pump(300);
        Check(element.Text == text, $"the original stays: {text}, not {element.Text}");
    }

    private static void Pump(int milliseconds)
    {
        var time = Stopwatch.StartNew();
        while (time.ElapsedMilliseconds < milliseconds)
        {
            _translations.Pump();
            Thread.Sleep(5);
        }
    }

    private static void Wait(Func<bool> done, int milliseconds, string what)
    {
        var time = Stopwatch.StartNew();
        while (!done())
        {
            Check(time.ElapsedMilliseconds < milliseconds, $"{what} within {milliseconds} ms");
            Pump(5);
        }
    }

    private static void Check(bool ok, string what)
    {
        if (!ok)
        {
            Console.WriteLine($"FAILED: {what}\n{string.Join("\n", Screen.Messages)}\n{string.Join(" | ", Screen.Writes)}");
            Environment.Exit(1);
        }
    }

    private static void Tell(string what)
    {
        Console.WriteLine(what);
        Console.ReadLine();
    }
}

internal sealed class Element
{
    public string? Text;
    public bool Visible = true;
}

internal sealed class FakeScreen : IScreen
{
    public readonly List<string> Messages = [];
    public readonly List<string> Writes = [];

    public bool IsVisible(object target) => ((Element)target).Visible;

    public string? Read(object target) => ((Element)target).Text;

    public void Write(object target, string text)
    {
        Writes.Add(text);
        ((Element)target).Text = text;
    }

    public bool CanDraw(string text) => !text.Contains('뷁');

    public void Log(string message) => Messages.Add(message);
}
