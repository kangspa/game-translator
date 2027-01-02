using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using GameTranslator;

// run.py answers every request by replacing each Chinese character with 가 and each English word with 나.
// It starts and connects the server when this program asks for it on standard output.
Console.OutputEncoding = System.Text.Encoding.UTF8;
var screen = new FakeScreen();
var translations = new Translations(screen, "ko", int.Parse(args[0]), TimeSpan.FromMilliseconds(100));

// The app is not running.
var first = new Element();
var watch = Stopwatch.StartNew();
Set(first, "打击敌人");
Check(watch.ElapsedMilliseconds < 50, "showing a text does not wait for the app");
Wait(() => screen.Messages.Count > 0, 10_000);
Pump(500);
Check(first.Text == "打击敌人", "the original stays while the app is not running");
Element[] early = [.. "零一二三四五六七八九".Select(digit => new Element { Visible = false, Text = $"早{digit}" })];
foreach (Element element in early)
{
    Set(element, element.Text!);
}

// The app runs, but no game is picked: requests are held and then answered with 503.
Tell("start");
Pump(1500);
Check(first.Text == "打击敌人", "the original stays while no game is picked");
Check(screen.Messages.Count == 1, "one message for all failed requests");

Tell("connect");
Wait(() => first.Text == "가가가가", 5000);
Check(screen.Messages.Any(message => message.Contains("connected")), "the connection is reported");
Check(early.Count(element => element.Text == "가가") <= 1, "failures without the app do not put a visible text last");
Wait(() => early.All(element => element.Text == "가가"), 5000);

// Shortest visible text first, one request for the same text on two elements.
Element slow = new(), old = new(), same = new(), hidden = new() { Visible = false }, newest = new();
Set(slow, "慢");
Pump(50);
Set(old, "旧文字");
Set(same, "旧文字");
Set(newest, "新文字啊");
Set(hidden, "看不见的字");
screen.Writes.Clear();
Wait(() => hidden.Text != "看不见的字", 5000);
Check(screen.Writes.SequenceEqual(["가", "가가가", "가가가", "가가가가", "가가가가가"]), "shortest visible first, hidden last");
Check(old.Text == "가가가" && same.Text == old.Text && newest.Text == "가가가가", "both elements are updated");

// A page of cards, of which only the first ones fit on the screen, with a long text among them.
const string digits = "零一二三四五六七八九";
Element[] page = [.. Enumerable.Range(0, 300).Select(i => new Element { Visible = i < 15 })];
Element longText = new(), nextPage = new() { Visible = false };
string[] lines = [.. digits.Select(digit => $"长{digit}" + new string('文', 40))];
Set(slow, "慢慢慢慢");
Pump(50);
Set(longText, string.Join('\n', lines));
foreach ((int i, Element element) in page.Index())
{
    Set(element, $"卡{digits[i / 100]}{digits[i / 10 % 10]}{digits[i % 10]}");
}
Wait(() => page.Take(15).All(element => element.Text == "가가가가"), 5000);
Check(page.Count(element => element.Text == "가가가가") == 15, "the cards on the screen go before all others");
Set(nextPage, "另外一页");
page[200].Visible = true;
Wait(() => page[200].Text == "가가가가", 5000);
Check(longText.Text!.StartsWith('长') && nextPage.Text == "另外一页", "a card that scrolls into view does not wait for a long text");
Wait(() => longText.Text!.StartsWith('가'), 5000);
Check(page.Count(element => element.Text == "가가가가") == 16, "a long text on the screen goes before hidden ones");
Wait(() => page.All(element => element.Text == "가가가가"), 20_000);

// A text the app cannot answer does not stop the others, not even hidden ones, and is given up in the end.
Element broken = new(), after = new(), below = new() { Visible = false }, pointedAt = new();
Set(broken, "坏");
Pump(100);
Set(after, "后面");
Set(below, "下面的");
pointedAt.Tooltip = translations.Show(pointedAt, Place.Tooltip, "说明文字");
Wait(() => after.Text == "가가" && below.Text == "가가가" && pointedAt.Tooltip == "가가가가", 5000);
Wait(() => screen.Messages.Any(message => message.Contains("failed three times")), 5000);
Check(broken.Text == "坏", "a failed text keeps its original");
broken.Text = null;

// A counter is one text.
var counter = new Element();
Set(counter, "剩余 5 秒");
Wait(() => counter.Text == "가가 5 가", 5000);
Set(counter, "剩余 12 秒");
Check(counter.Text == "가가 12 가", "a known text with another number needs no request");
Set(counter, counter.Text!);
Check(counter.Text == "가가 12 가", "a translation is not translated again");

// Templates: the app gets the template, the UI gets the filled-in translation.
int damage = 7;
const string template = "造成 {Damage:diff()} 点伤害";
string Fill(string text) => text.Replace("{Damage:diff()}", damage.ToString());
void AddDamage() => translations.AddPiece(Fill(template), template, answer => damage == 7 ? Fill(answer) : null);
var card = new Element();
AddDamage();
Set(card, "[center]" + Fill(template) + "[/center]");
Wait(() => card.Text == "[center]가가 7 가가가[/center]", 5000);
var changed = new Element();
damage = 8;
Set(changed, "造成 7 点伤害");
Check(changed.Text == "造成 7 点伤害", "values that changed are not filled into an old text");

// A mod shows its own icon in the finished text: the translation gets that icon too, right when it arrives.
const string star = "[img]res://a/star.png[/img]", ownStar = "[img]res://mod/own.png[/img]";
translations.AddPiece($"获得 2 {star}", "获得 {Stars}", answer => answer.Replace("{Stars}", $"2 {star}"));
Element starred = new(), starredLine = new();
Set(starred, $"获得 2 {ownStar}");
Set(starredLine, $"[center]获得 2 {ownStar}\n[gold]가시[/gold][/center]");
Wait(() => starred.Text == $"가가 2 {ownStar}", 5000);
Check(starredLine.Text == $"[center]가가 2 {ownStar}\n[gold]가시[/gold][/center]", "a part of a card's text with another icon");

// The mod list: a description inside text that the game made. The other foreign lines are translated on their own.
const string description = "机娘角色美化\n作者保留权利";
translations.AddLastingPiece(description, insideOthers: true);
var panel = new Element();
Set(panel, $"Author: 阿塔\r\n\r\n{description}\r\n");
Wait(() => panel.Text == "나: 가가\r\n\r\n가가가가가가\n가가가가가가\r\n", 5000);

// The main menu's list of all mods: one request per name, and none for the whole list.
foreach (string name in new[] { "机娘", "Vanilla Saves", "幻想乡" })
{
    translations.AddLastingPiece(name, insideOthers: false);
}
var mods = new Element();
Set(mods, "불러온 모드: 机娘, BaseLib, Vanilla Saves, Bernuell - 베르뉴엘, 幻想乡");
Wait(() => mods.Text == "불러온 모드: 가가, BaseLib, 나 나, Bernuell - 베르뉴엘, 가가가", 5000);

// The same names in a description are words of its sentence.
const string needs = "需要机娘和幻想乡还有Vanilla Saves";
translations.AddLastingPiece(needs, insideOthers: true);
Element alone = new(), inside = new();
Set(alone, needs);
Set(inside, $"[b]{needs}[/b]");
Check(alone.Text == needs && inside.Text == $"[b]{needs}[/b]", "a description is not translated in parts");
Wait(() => alone.Text == "가가가가가가가가가가나 나" && inside.Text == $"[b]{alone.Text}[/b]", 5000);

// English counts only when a mod shows it and it reads like text.
Element english = new(), code = new();
Set(english, "Fast mode");
Check(translations.IsForeign("Point-Grow") && translations.IsForeign("Undo And Restart"), "names made of words are text");
Check(!translations.IsForeign("BaseLib") && !translations.IsForeign("[img]res://a/some words.png[/img]"), "code is not");
screen.FromMod = true;
Set(code, "res://Mod/images/a_b.png");
Set(code, "v1.2.3 BaseLib F7 HP");
Check(code.Text == "v1.2.3 BaseLib F7 HP", "codes are not text");
Check(translations.IsForeign("Ox"), "a word of two letters is text");
var button = new Element();
Set(button, "Fast mode");
Wait(() => button.Text == "나 나", 5000);

// A known text can be a word of another sentence by chance, which is then one text for the app.
Element sentence = new(), suffix = new();
translations.Know("Choose", "선택");
translations.AddPiece("Choose", "Choose", answer => answer);
Set(sentence, "Choose main or dynamic card art. Saved immediately.");
Wait(() => sentence.Text == "나 나 나 나 나 나. 나 나.", 5000);
Set(suffix, "[gold]Choose[/gold]+ (2)");
Check(suffix.Text == "[gold]선택[/gold]+ (2)", "a known text without other words is not a new text");
screen.FromMod = false;

// Letter by letter: the parts in between are not worth a request.
Set(slow, "慢慢");
Pump(50);
var typed = new Element();
for (int length = 1; length <= 6; length++)
{
    Set(typed, "一个字一个字"[..length]);
    Pump(10);
}
Wait(() => typed.Text == "가가가가가가", 5000);

// Another element grows out of the same text, but this one keeps it.
Element unchanged = new() { Visible = false }, grown = new();
Set(slow, "慢慢慢");
Pump(50);
Set(unchanged, "战斗");
Set(grown, "战斗");
Set(grown, "战斗开始");
Wait(() => unchanged.Text == "가가" && grown.Text == "가가가가", 5000);

// One text on many elements.
Element[] many = [.. Enumerable.Range(0, 80).Select(_ => new Element())];
foreach (Element element in many)
{
    Set(element, "开关");
}
Wait(() => many.All(element => element.Text == "가가"), 5000);

// The app has no translation.
var kept = new Element();
Set(kept, "留");
Pump(300);
Set(kept, "留");
Pump(300);
Check(kept.Text == "留", "an unchanged answer keeps the original");

// Tooltips are separate from the text of the same element.
card.Tooltip = translations.Show(card, Place.Tooltip, "提示");
Wait(() => card.Tooltip == "가가", 5000);

// A mod's sentence with an official name in it.
var mixed = new Element();
Set(mixed, "获得 가시");
Wait(() => mixed.Text == "가가 가시", 5000);

// The app may leave a foreign word in a translation; that does not make it a new text.
var foreignWord = new Element();
translations.Know("Draw {X}", "{X} 力 뽑기");
translations.MarkTranslated("3 力 뽑기", "Draw {X}");
Set(foreignWord, "[center]3 力 뽑기[/center]");
Pump(100);
Check(foreignWord.Text == "[center]3 力 뽑기[/center]", "a translation is final");

// An element that draws its own texts draws again when there is an answer. Its arrows and bullets are not text.
var list = new Element();
string Paint(string text) => translations.Draw(list, text, whole => whole.Length > 6);
Check(Paint("▶  侧栏") == "▶  侧栏" && translations.Measure("▶  侧栏") == "▶  侧栏", "the original until there is an answer");
Wait(() => list.Redraws == 1, 5000);
Check(translations.Measure("▶  侧栏") == "▶  가가", "the translation is measured before it is drawn");
Check(Paint("▶  侧栏") == "▶  가가" && Paint("▼  侧栏") == "▼  가가", "one text with any arrow");
Check(translations.Measure("没画过") == "没画过", "only drawn texts change their size");

// A mod measures a text and draws a cut one: the app gets the whole text, if it is clear which one that is.
translations.Measure("很长的模组名字");
Check(Paint("很长的模...") == "很长的模...", "a cut original");
Wait(() => Paint("很长的模...") == "가가가가가가가", 5000);
translations.Measure("同样的开头甲乙");
translations.Measure("同样的开头丙丁");
translations.Measure("载入完");
Paint("同样的...");
Paint("载入...");
Wait(() => Paint("载入...") == "가가...", 5000);
Check(Paint("同样的...") == "同样的...", "a cut text that could be one of two");

// Long texts go line by line, unless a line break is inside a placeholder.
string manyLines = string.Join('\n', Enumerable.Repeat(" Draw {Cards:diff()} cards.", 20));
Check(GameText.Cut(manyLines).Length == 20, "one request per line");
Check(GameText.Cut(manyLines + "{InCombat:\n(Hits {Hits:diff()} times)|}").Length == 1, "a placeholder is not cut in two");
Check(await GameText.Translate(" Draw. ", text => Task.FromResult($"<{text}>")) == " <Draw.> ", "spaces are kept");

Tell("done");
return;

void Set(Element element, string text) => element.Text = translations.Show(element, Place.Text, text);

void Pump(int milliseconds)
{
    var time = Stopwatch.StartNew();
    while (time.ElapsedMilliseconds < milliseconds)
    {
        translations.Pump();
        Thread.Sleep(5);
    }
}

void Wait(Func<bool> done, int milliseconds, [System.Runtime.CompilerServices.CallerArgumentExpression(nameof(done))] string what = "")
{
    var time = Stopwatch.StartNew();
    while (!done())
    {
        Check(time.ElapsedMilliseconds < milliseconds, $"{what} within {milliseconds} ms");
        Pump(5);
    }
}

void Check(bool ok, string what)
{
    if (!ok)
    {
        Console.Error.WriteLine($"FAILED: {what}\n{string.Join('\n', screen.Messages)}\n{string.Join(" | ", screen.Writes)}");
        Environment.Exit(1);
    }
}

void Tell(string what)
{
    Console.WriteLine(what);
    Console.ReadLine();
}

internal sealed class Element
{
    public string? Text;
    public string? Tooltip;
    public int Redraws;
    public bool Visible = true;
}

internal sealed class FakeScreen : IScreen
{
    public readonly List<string> Messages = [];
    public readonly List<string> Writes = [];
    public bool FromMod;

    public bool IsVisible(object target) => ((Element)target).Visible;

    public string? Read(object target, Place place) => place switch
    {
        Place.Drawn => "",
        Place.Tooltip => ((Element)target).Tooltip,
        _ => ((Element)target).Text,
    };

    public void Write(object target, Place place, string text)
    {
        Writes.Add(text);
        if (place == Place.Drawn)
        {
            ((Element)target).Redraws++;
            return;
        }
        (place == Place.Tooltip ? ref ((Element)target).Tooltip : ref ((Element)target).Text) = text;
    }

    public bool CalledByMod() => FromMod;

    public void Log(string message) => Messages.Add(message);
}
