"""Documentation-only ManimGL scenes. No application imports, DB or AI requests."""
import json
from pathlib import Path
from manimlib import *

DATA = json.loads(Path(__file__).with_name("metrics.json").read_text(encoding="utf-8"))
INK = "#E9EFF9"
MUTED = "#A7B5C9"
BLUE = "#7B9FFF"
TEAL = "#50DFC0"

def text(value, size=32, color=INK):
    return Text(value, font_size=size, color=color)

class RetrievalExplainer(Scene):
    def construct(self):
        heading = text("Why dictionary expansion + BM25?", 40).to_edge(UP)
        self.play(Write(heading))
        query = text("현장실습", 52)
        self.play(FadeIn(query))
        tokens = VGroup(*[text(s, 42, BLUE) for s in ["현장", "장실", "실습"]]).arrange(RIGHT, buff=0.65)
        note = text("Character bigrams: adjacent pairs within a word", 25, MUTED).next_to(tokens, DOWN)
        self.play(ReplacementTransform(query, tokens), FadeIn(note))
        self.wait(1.5)
        self.play(FadeOut(tokens), FadeOut(note))
        sub = text("Offline positive-score recall | 29 gold pairs", 27, MUTED).next_to(heading, DOWN)
        self.play(FadeIn(sub))
        rows = VGroup()
        for row in DATA["retrieval"]:
            label = text(row["label"], 27)
            bar = Rectangle(width=4.5*row["found"]/row["gold"], height=0.35, stroke_width=0,
                            fill_color=TEAL if row["label"]=="Dictionary bigram" else BLUE, fill_opacity=1)
            score = text(f'{row["found"]}/{row["gold"]}  |  {row["positive"]} positive', 25)
            label.move_to([-4.9,0,0], aligned_edge=LEFT)
            bar.move_to([-0.8,0,0], aligned_edge=LEFT)
            score.move_to([4.15,0,0], aligned_edge=LEFT)
            rows.add(VGroup(label,bar,score))
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.48).move_to(ORIGIN)
        rows.scale(min(1, 12.7/rows.get_width()))
        for label,bar,score in rows:
            self.play(FadeIn(label), GrowFromEdge(bar,LEFT), FadeIn(score),run_time=0.7)
        footer=text("Same 21 excerpts; 15 queries. Ranking only, no runtime pruning.",24,MUTED).to_edge(DOWN)
        self.play(FadeIn(footer))
        self.wait(3)
        self.play(FadeOut(rows),FadeOut(sub),FadeOut(footer))
        conclusion=VGroup(text("28/29 vs 28/29",52,TEAL),
                          text("115 vs 158 positive-score pairs",33),
                          text("Dictionary expansion needs no generation call.",27),
                          text("Offline draft gold; not production accuracy or cost savings.",22,MUTED)).arrange(DOWN,buff=0.4)
        self.play(FadeIn(conclusion))
        self.wait(3)

class CacheExplainer(Scene):
    def construct(self):
        title=text("Reuse public analysis, not personal decisions",37).to_edge(UP)
        self.play(Write(title))
        def card(label,detail,position,color):
            box=RoundedRectangle(width=3.8,height=1.5,corner_radius=0.12,stroke_color=color,stroke_width=2)
            content=VGroup(text(label,30,color),text(detail,20)).arrange(DOWN,buff=0.18)
            return VGroup(box,content).move_to(position)
        common=card("Common analysis","source + revision + evidence",UP*0.9,BLUE)
        a=card("User A","individual judgment",LEFT*3+DOWN*1.3,TEAL)
        b=card("User B","individual judgment",RIGHT*3+DOWN*1.3,TEAL)
        arrows=VGroup(Arrow(common.get_bottom(),a.get_top(),buff=0.08),Arrow(common.get_bottom(),b.get_top(),buff=0.08))
        self.play(FadeIn(common))
        self.play(*[GrowArrow(x) for x in arrows],FadeIn(a),FadeIn(b))
        self.play(FadeIn(text("Never share a user's profile or final judgment.",25,MUTED).to_edge(DOWN)))
        self.wait(2)
        self.play(*[FadeOut(x) for x in self.mobjects if x is not title])
        cache=DATA["cache"]
        rows=VGroup()
        for i,label in enumerate(["Cold (2 calls)","Warm (1 call)"]):
            ms=cache["latency_ms"][i][1]; usd=cache["estimated_usd"][i][1]
            rows.add(VGroup(text(label,30,BLUE if i==0 else TEAL),
                text(f"{ms/1000:.3f} s",42),
                text(f"USD {usd:.6f} estimated",24)).arrange(DOWN,buff=0.3))
        rows.arrange(RIGHT,buff=1.6)
        footer=text("Single synthetic r13 cold/warm pair; not a production average.",23,MUTED).to_edge(DOWN)
        self.play(FadeIn(rows),FadeIn(footer))
        self.wait(4)
