interface RankRuleRow {
  rank: string
  initialPt: string
  promotionPt: string
  fourthPt: string
}

Page({
  data: {
    rankRules: [
      { rank: "新人", initialPt: "0", promotionPt: "20", fourthPt: "0" },
      { rank: "9级", initialPt: "0", promotionPt: "20", fourthPt: "0" },
      { rank: "8级", initialPt: "0", promotionPt: "20", fourthPt: "0" },
      { rank: "7级", initialPt: "0", promotionPt: "20", fourthPt: "0" },
      { rank: "6级", initialPt: "0", promotionPt: "40", fourthPt: "0" },
      { rank: "5级", initialPt: "0", promotionPt: "60", fourthPt: "0" },
      { rank: "4级", initialPt: "0", promotionPt: "80", fourthPt: "0" },
      { rank: "3级", initialPt: "0", promotionPt: "100", fourthPt: "0" },
      { rank: "2级", initialPt: "0", promotionPt: "100", fourthPt: "-15" },
      { rank: "1级", initialPt: "0", promotionPt: "100", fourthPt: "-30" },
      { rank: "初段", initialPt: "200", promotionPt: "400", fourthPt: "-45" },
      { rank: "二段", initialPt: "400", promotionPt: "800", fourthPt: "-60" },
      { rank: "三段", initialPt: "600", promotionPt: "1200", fourthPt: "-75" },
      { rank: "四段", initialPt: "800", promotionPt: "1600", fourthPt: "-90" },
      { rank: "五段", initialPt: "1000", promotionPt: "2000", fourthPt: "-105" },
      { rank: "六段", initialPt: "1200", promotionPt: "2400", fourthPt: "-120" },
      { rank: "七段", initialPt: "1400", promotionPt: "2800", fourthPt: "-135" },
      { rank: "八段", initialPt: "1600", promotionPt: "3200", fourthPt: "-150" },
      { rank: "九段", initialPt: "1800", promotionPt: "3600", fourthPt: "-165" },
      { rank: "十段", initialPt: "2000", promotionPt: "4000", fourthPt: "-180" },
      { rank: "天凤位", initialPt: "—", promotionPt: "—", fourthPt: "—" },
    ] as RankRuleRow[],
  },
})
