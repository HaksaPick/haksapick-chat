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
    return Text(value, font="Noto Sans CJK KR", font_size=size, color=color)

RETRIEVAL_LABELS = {
    "Keyword": "키워드 검색",
    "BM25 bigram": "BM25 + Bigram",
    "Dictionary bigram": "사전 확장 + Bigram",
    "Claude bigram": "Claude 확장 + Bigram",
}

class RetrievalExplainer(Scene):
    def construct(self):
        heading = text("왜 관련어 확장과 BM25를 선택했을까?", 40).to_edge(UP)
        self.play(Write(heading))
        query = text("현장실습", 52)
        self.play(FadeIn(query))
        tokens = VGroup(*[text(s, 42, BLUE) for s in ["현장", "장실", "실습"]]).arrange(RIGHT, buff=0.65)
        note = text("문자 Bigram: 단어를 인접한 두 글자씩 분리", 25, MUTED).next_to(tokens, DOWN)
        self.play(ReplacementTransform(query, tokens), FadeIn(note))
        self.wait(1.5)
        self.play(FadeOut(tokens), FadeOut(note))
        sub = text("오프라인 검색 비교 | 관련 정답 29쌍", 27, MUTED).next_to(heading, DOWN)
        self.play(FadeIn(sub))
        rows = VGroup()
        for row in DATA["retrieval"]:
            label = text(RETRIEVAL_LABELS[row["label"]], 25)
            label.scale(min(1, 3.9 / label.get_width()))
            bar = Rectangle(width=4.5*row["found"]/row["gold"], height=0.35, stroke_width=0,
                            fill_color=TEAL if row["label"]=="Dictionary bigram" else BLUE, fill_opacity=1)
            score = text(f'{row["found"]}/{row["gold"]}  |  양수 {row["positive"]}개', 25)
            label.move_to([-4.9,0,0], aligned_edge=LEFT)
            bar.move_to([-0.8,0,0], aligned_edge=LEFT)
            score.move_to([4.15,0,0], aligned_edge=LEFT)
            rows.add(VGroup(label,bar,score))
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.48).move_to(ORIGIN)
        rows.scale(min(1, 12.7/rows.get_width()))
        for label,bar,score in rows:
            self.play(FadeIn(label), GrowFromEdge(bar,LEFT), FadeIn(score),run_time=0.7)
        footer=text("동일 공지 발췌 21개 · 질의 15개 | 순위 비교, 운영 후보 제거 없음",24,MUTED).to_edge(DOWN)
        self.play(FadeIn(footer))
        self.wait(3)
        self.play(FadeOut(rows),FadeOut(sub),FadeOut(footer))
        conclusion=VGroup(text("28/29 대 28/29",52,TEAL),
                          text("양수 점수 후보 115쌍 대 158쌍",33),
                          text("사전 기반 확장은 추가 LLM 생성 호출이 없다.",27),
                          text("오프라인 검토용 정답 기준 · 운영 정확도나 비용 절감률 아님",22,MUTED)).arrange(DOWN,buff=0.4)
        self.play(FadeIn(conclusion))
        self.wait(3)

class CacheExplainer(Scene):
    def construct(self):
        title=text("공통 분석은 재사용하고 개인별 판단은 분리",37).to_edge(UP)
        self.play(Write(title))
        def card(label,detail,position,color):
            box=RoundedRectangle(width=3.8,height=1.5,corner_radius=0.12,stroke_color=color,stroke_width=2)
            content=VGroup(text(label,30,color),text(detail,20)).arrange(DOWN,buff=0.18)
            content.scale(min(1, 3.45 / content.get_width(), 1.25 / content.get_height()))
            return VGroup(box,content).move_to(position)
        common=card("공통 공지 분석","원문 · 버전 · 근거",UP*0.9,BLUE)
        a=card("사용자 A","개인별 맞춤 판단",LEFT*3+DOWN*1.3,TEAL)
        b=card("사용자 B","개인별 맞춤 판단",RIGHT*3+DOWN*1.3,TEAL)
        arrows=VGroup(Arrow(common.get_bottom(),a.get_top(),buff=0.08),Arrow(common.get_bottom(),b.get_top(),buff=0.08))
        self.play(FadeIn(common))
        self.play(*[GrowArrow(x) for x in arrows],FadeIn(a),FadeIn(b))
        self.play(FadeIn(text("사용자 정보와 최종 판단은 다른 사용자와 공유하지 않는다.",25,MUTED).to_edge(DOWN)))
        self.wait(2)
        self.play(*[FadeOut(x) for x in self.mobjects if x is not title])
        cache=DATA["cache"]
        rows=VGroup()
        for i,label in enumerate(["캐시 미사용 (2회 호출)","캐시 재사용 (1회 호출)"]):
            ms=cache["latency_ms"][i][1]; usd=cache["estimated_usd"][i][1]
            rows.add(VGroup(text(label,30,BLUE if i==0 else TEAL),
                text(f"{ms/1000:.3f}초",42),
                text(f"추정 비용 USD {usd:.6f}",24)).arrange(DOWN,buff=0.3))
        rows.arrange(RIGHT,buff=1.2)
        rows.scale(min(1, 12.4 / rows.get_width()))
        footer=text("합성 사례 r13의 단일 비교 · 운영 평균이 아님",23,MUTED).to_edge(DOWN)
        self.play(FadeIn(rows),FadeIn(footer))
        self.wait(4)
