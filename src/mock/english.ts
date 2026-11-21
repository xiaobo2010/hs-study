import type { PracticeSet, WordItem, WritingTask } from './types'

export const words: WordItem[] = [
  {
    id: 'w-1',
    word: 'distinguish',
    phonetic: '/dɪˈstɪŋɡwɪʃ/',
    pos: 'v.',
    meaning: '区分；辨别；使杰出',
    example: 'It is important to distinguish fact from opinion when reading news.',
    exampleZh: '读新闻时，区分事实与观点很重要。',
    collocation: 'distinguish A from B / be distinguished for',
    isNew: true,
  },
  {
    id: 'w-2',
    word: 'comprehensive',
    phonetic: '/ˌkɒmprɪˈhensɪv/',
    pos: 'adj.',
    meaning: '全面的；综合的',
    example: 'The textbook provides a comprehensive guide to senior math.',
    exampleZh: '这本教材全面覆盖了高中数学内容。',
    collocation: 'a comprehensive review 综合复习',
    isNew: true,
  },
  {
    id: 'w-3',
    word: 'inevitable',
    phonetic: '/ɪnˈevɪtəbl/',
    pos: 'adj.',
    meaning: '不可避免的',
    example: 'Change is inevitable; what matters is how we respond to it.',
    exampleZh: '变化不可避免，重要的是我们如何应对。',
    collocation: 'an inevitable result 必然结果',
    isNew: true,
  },
  {
    id: 'w-4',
    word: 'remarkable',
    phonetic: '/rɪˈmɑːkəbl/',
    pos: 'adj.',
    meaning: '非凡的；显著的',
    example: 'She made remarkable progress in English within one term.',
    exampleZh: '她一个学期内英语进步显著。',
    collocation: 'be remarkable for 因……而非凡',
    isNew: true,
  },
  {
    id: 'w-5',
    word: 'potential',
    phonetic: '/pəˈtenʃl/',
    pos: 'adj. / n.',
    meaning: '潜在的；潜力',
    example: 'Every student has the potential to go beyond expectations.',
    exampleZh: '每个学生都有超越期待的潜力。',
    collocation: 'unlock one\'s potential 激发潜力',
    isNew: true,
  },
  {
    id: 'w-6',
    word: 'abandon',
    phonetic: '/əˈbændən/',
    pos: 'v.',
    meaning: '放弃；抛弃',
    example: 'Never abandon a task simply because it looks difficult.',
    exampleZh: '不要仅仅因为困难就放弃一项任务。',
    collocation: 'abandon oneself to 沉溺于',
    isNew: false,
  },
  {
    id: 'w-7',
    word: 'contribute',
    phonetic: '/kənˈtrɪbjuːt/',
    pos: 'v.',
    meaning: '贡献；促成；投稿',
    example: 'Regular reading contributes to a larger vocabulary.',
    exampleZh: '经常阅读有助于扩大词汇量。',
    collocation: 'contribute to 促成；有助于',
    isNew: false,
  },
  {
    id: 'w-8',
    word: 'circumstance',
    phonetic: '/ˈsɜːkəmstəns/',
    pos: 'n.',
    meaning: '环境；情况',
    example: 'Under no circumstances should we give up on ourselves.',
    exampleZh: '任何情况下都不应放弃自己。',
    collocation: 'under no circumstances 决不',
    isNew: false,
  },
  {
    id: 'w-9',
    word: 'achieve',
    phonetic: '/əˈtʃiːv/',
    pos: 'v.',
    meaning: '达到；取得',
    example: 'Working together helped us achieve our goal.',
    exampleZh: '齐心协力帮助我们实现了目标。',
    collocation: 'achieve a goal 实现目标',
    isNew: true,
  },
  {
    id: 'w-10',
    word: 'challenge',
    phonetic: '/ˈtʃælɪndʒ/',
    pos: 'n.',
    meaning: '挑战；难题',
    example: 'Speaking in front of the class was a challenge for me.',
    exampleZh: '在全班面前发言对我来说是个挑战。',
    collocation: 'face a challenge 面对挑战',
    isNew: true,
  },
  {
    id: 'w-11',
    word: 'decision',
    phonetic: '/dɪˈsɪʒən/',
    pos: 'n.',
    meaning: '决定；抉择',
    example: 'We listened to everyone before making a decision.',
    exampleZh: '我们听取了所有人的意见才作出决定。',
    collocation: 'make a decision 作决定',
    isNew: true,
  },
  {
    id: 'w-12',
    word: 'environment',
    phonetic: '/ɪnˈvaɪrənmənt/',
    pos: 'n.',
    meaning: '环境',
    example: 'Taking the bus is one way to protect the environment.',
    exampleZh: '乘公交车是保护环境的一种方式。',
    collocation: 'protect the environment 保护环境',
    isNew: false,
  },
  {
    id: 'w-13',
    word: 'improve',
    phonetic: '/ɪmˈpruːv/',
    pos: 'v.',
    meaning: '改进；提高',
    example: 'Keeping a diary can improve your writing skills.',
    exampleZh: '写日记可以提高你的写作能力。',
    collocation: 'improve your skills 提高技能',
    isNew: true,
  },
  {
    id: 'w-14',
    word: 'knowledge',
    phonetic: '/ˈnɒlɪdʒ/',
    pos: 'n.',
    meaning: '知识；学问',
    example: 'The project gave us a better knowledge of local history.',
    exampleZh: '这个项目让我们更了解当地的历史。',
    collocation: 'a knowledge of history 对历史的了解',
    isNew: true,
  },
  {
    id: 'w-15',
    word: 'responsibility',
    phonetic: '/rɪˌspɒnsəˈbɪləti/',
    pos: 'n.',
    meaning: '责任；职责',
    example: 'Each group member takes responsibility for one part of the project.',
    exampleZh: '每位组员负责项目的一个部分。',
    collocation: 'take responsibility for 对……负责',
    isNew: true,
  },
  {
    id: 'w-16',
    word: 'volunteer',
    phonetic: '/ˌvɒlənˈtɪə/',
    pos: 'n. / v.',
    meaning: '志愿者；自愿做',
    example: 'Several students volunteered to help at the school event.',
    exampleZh: '几名学生自愿到学校活动中帮忙。',
    collocation: 'volunteer to do sth. 自愿做某事',
    isNew: false,
  },
]

export const practiceSet: PracticeSet = {
  vocab: [
    {
      id: 'v-1',
      stem: 'The government\'s new policy is expected to ______ the development of clean energy.',
      options: ['simulate', 'stimulate', 'stipulate', 'subscribe'],
      answer: 1,
      explanation: '形近词辨析：stimulate 刺激、促进；simulate 模拟。句意：新政策有望促进清洁能源发展。',
    },
    {
      id: 'v-2',
      stem: 'After months of training, she has acquired a ______ understanding of first aid.',
      options: ['complicated', 'comprehensive', 'confidential', 'conservative'],
      answer: 1,
      explanation: 'comprehensive 全面的、综合的；complicated 复杂的。句意：全面掌握急救知识。',
    },
    {
      id: 'v-3',
      stem: 'Reading widely is ______ to building a rich vocabulary.',
      options: ['indispensable', 'inevitable', 'influential', 'initial'],
      answer: 0,
      explanation: 'be indispensable to 对……必不可少；inevitable 不可避免的，语义不符。',
    },
    {
      id: 'v-4',
      stem: 'The scientist was awarded for her ______ contribution to cancer research.',
      options: ['reliable', 'reasonable', 'remarkable', 'renewable'],
      answer: 2,
      explanation: 'remarkable 非凡的，与 be awarded 语义呼应；renewable 可再生的。',
    },
  ],
  grammar: [
    {
      id: 'g-1',
      sentence: 'The survey ______ (conduct) among 2,000 students revealed a worrying trend.',
      answer: 'conducted',
      given: true,
      explanation: 'survey 与 conduct 为逻辑上的被动关系，用过去分词 conducted 作后置定语。',
    },
    {
      id: 'g-2',
      sentence: '______ (give) more time, the team could have finished the project.',
      answer: 'Given',
      given: true,
      explanation: '“Given + 名词”是条件状语的固定表达，意为“如果假如有……”。',
    },
    {
      id: 'g-3',
      sentence: 'Hardly ______ he arrived at the station when the train pulled out.',
      answer: 'had',
      given: false,
      explanation: 'Hardly … when … 句型：前半句用过去完成时并部分倒装，故填 had。',
    },
    {
      id: 'g-4',
      sentence: 'This is the very book ______ I have been longing for.',
      answer: 'that',
      given: false,
      explanation: '先行词被 the very 修饰时，定语从句关系代词只能用 that。',
    },
  ],
  grammarCloze: {
    passage:
      'When Zhao Lin returned to her mountain village after college, she found that the children there had few books to read. She decided to turn an old wooden house into ___1___ small library. At first, many villagers doubted ___2___ the project could work, believing that children would rather play outside than read quietly. But Zhao Lin refused to give up. She painted the walls with colorful pictures and placed soft cushions near the windows, ___3___ made the room warm and inviting. Within weeks, children began to visit every afternoon. Some read stories aloud to their younger brothers and sisters, ___4___ others helped organize the shelves. The library soon became ___5___ place for the whole village. One retired teacher, Mr. Chen, offered ___6___ free reading lessons every weekend, and his patience gradually turned shy kids into confident readers. ___7___ by what he saw, a local businessman donated two hundred new books. By the end of the year, the little library ___8___ the support of everyone in the village. What impressed visitors ___9___ was not the books themselves, but the way the children protected the room as if it ___10___ their own treasure.',
    blanks: [
      {
        no: 1,
        given: null,
        answer: 'a',
        point: '冠词',
        explanation: '单数可数名词 library 前表泛指，用不定冠词 a。',
      },
      {
        no: 2,
        given: null,
        answer: 'whether',
        point: '宾语从句',
        explanation: 'doubt 后接宾语从句表"是否"，用 whether 引导。',
      },
      {
        no: 3,
        given: null,
        answer: 'which',
        point: '定语从句',
        explanation: '逗号后非限制性定语从句指代前面整个句子，用 which 引导。',
      },
      {
        no: 4,
        given: null,
        answer: 'while',
        point: '并列连词',
        explanation: '"一些孩子读书，另一些整理书架"，用 while 表对比。',
      },
      {
        no: 5,
        given: 'popular',
        answer: 'the most popular',
        point: '形容词最高级',
        explanation: 'became 后作表语，多音节形容词最高级 the most popular。',
      },
      {
        no: 6,
        given: 'give',
        answer: 'to give',
        point: '非谓语动词',
        explanation: 'offer to do sth. 固定搭配，offer 后接不定式作宾语。',
      },
      {
        no: 7,
        given: 'move',
        answer: 'Moved',
        point: '非谓语动词',
        explanation: '句首状语，businessman 与 move 为被动关系，用过去分词，注意句首大写。',
      },
      {
        no: 8,
        given: 'win',
        answer: 'had won',
        point: '时态',
        explanation: '"By the end of + 过去时间"，主句用过去完成时 had won。',
      },
      {
        no: 9,
        given: 'much',
        answer: 'most',
        point: '副词最高级',
        explanation: 'much 的最高级 most，修饰动词 impressed。',
      },
      {
        no: 10,
        given: 'be',
        answer: 'were',
        point: '虚拟语气',
        explanation: 'as if 表与现在事实相反的假设，be 动词用 were。',
      },
    ],
  },
  cloze: {
    passage:
      'Last winter, I signed up as a volunteer at a community kitchen. On my first morning, I stood in the doorway, unsure whether I could be of any (1) ____. The smell of soup and fresh bread (2) ____ me inside. The manager, a warm-hearted lady named Rosa, handed me an apron and said, "Just follow me." I spent the morning (3) ____ vegetables and chatting with the elderly guests. One of them, Mr. Miller, told me stories about his days as a sailor. When we (4) ____ the last tray, he gave me a wink and said, "You are a natural, kid." Walking home that evening, I realized that (5) ____ others does not require special skills — it begins with showing up. That small kitchen taught me a (6) ____ bigger than any textbook.',
    questions: [
      {
        options: ['use', 'help', 'luck', 'food'],
        answer: 1,
        explanation: 'be of any help 为固定搭配，“帮上忙”；与前文“不知道自己能否派上用场”呼应。',
      },
      {
        options: ['drew', 'pushed', 'forced', 'threw'],
        answer: 0,
        explanation: '气味把我“吸引”进来，draw 表吸引；force 语义过强。',
      },
      {
        options: ['chopping', 'buying', 'planting', 'counting'],
        answer: 0,
        explanation: '厨房志愿工作的合理动作是“切菜” chop vegetables，与下文聊天并列。',
      },
      {
        options: ['sold out', 'handed in', 'cleaned up', 'ran out'],
        answer: 2,
        explanation: '收拾最后一批餐盘 clean up；sell out 卖光，搭配不当。',
      },
      {
        options: ['serving', 'impressing', 'persuading', 'understanding'],
        answer: 0,
        explanation: '全文主题词复现：service / serve others 帮助他人，首尾呼应。',
      },
      {
        options: ['lesson', 'game', 'recipe', 'story'],
        answer: 0,
        explanation: '结尾点题“给我上了一课”，与 bigger than any textbook 呼应。',
      },
    ],
  },
  reading: {
    passage:
      'Teenagers need eight to ten hours of sleep, yet studies show that most high school students sleep fewer than seven. Lack of sleep does more than cause yawning in class: it weakens memory consolidation, which happens mostly during deep sleep. Ironically, the students who stay up latest are often those who feel most anxious about grades — anxiety keeps them awake, and sleeplessness lowers their performance, feeding the anxiety further. Schools that shifted their start times later by just thirty minutes reported measurable improvements in both attendance and test scores.',
    questions: [
      {
        id: 'r-1',
        stem: 'According to the passage, memory consolidation mainly takes place ______.',
        options: ['during deep sleep', 'in the morning class', 'while doing homework', 'after the exam'],
        answer: 0,
        explanation: '原文指出 memory consolidation "happens mostly during deep sleep"。',
      },
      {
        id: 'r-2',
        stem: 'What does the author imply about anxious students who stay up late?',
        options: [
          'They should give up exams.',
          'A vicious cycle forms between anxiety and sleeplessness.',
          'They perform better at night.',
          'Schools should cancel homework.',
        ],
        answer: 1,
        explanation: '"feeding the anxiety further" 提示焦虑与失眠互相强化的恶性循环。',
      },
    ],
  },
}

export const continuationTask: WritingTask = {
  title: '读后续写 · A Dog in the Rain',
  introZh: '阅读材料，续写两段使故事完整。注意：承接原文情节、呼应伏笔、语言连贯。',
  material:
    'The rain had been falling for two hours when Ethan heard the sound — a soft whimper coming from behind the school gate. He stopped, holding his umbrella tighter. There, pressed against the wet fence, sat a small brown dog, trembling, its fur plastered to its thin body.\n\nEthan hesitated. His mother had made it clear: no pets, not until they moved to a bigger place. Besides, the downpour was getting worse, and he was already late for dinner. He took a step forward — then stopped again. The dog looked up at him with dark, hopeful eyes.\n\n"You can\'t come with me," Ethan whispered. But the dog rose on shaky legs and took two small steps toward him. Thunder rolled across the sky. Ethan looked down the empty street, then back at the trembling creature. Nobody else was going to come for it — not tonight, in this storm.\n\nParagraph 1: Ethan knelt down in the rain…\nParagraph 2: The next morning, Ethan taped a handwritten notice on the school fence…',
  framework: [
    {
      label: 'Paragraph 1 情节走向（起句：Ethan knelt down in the rain…）',
      answer:
        'Ethan 克服顾虑：脱下外套裹住小狗，抱到屋檐下避雨；带回家后安置在储物间，分了半份晚餐给它。注意呼应雨夜环境描写与人物心理转变。',
    },
    {
      label: 'Paragraph 2 情节走向（起句：The next morning…）',
      answer:
        '第二天在校园栅栏张贴寻主启事；数日无人认领，母亲被儿子的坚持与小狗的乖巧打动，同意收养；结尾点题：善意未必是占有，负责到底的成全也是爱。',
    },
  ],
  review: {
    title: '学生续写习作 · 批改报告',
    prompt: '读后续写 A Dog in the Rain，满分 25 分。',
    paragraphs: [
      {
        text: 'Ethan knelt down in the rain, wrapping the shivering dog in his own jacket. "You are coming with me," he said, his voice firmer than he felt. Hurrying home, he tucked the dog into the storage room and shared half of his dinner with it.',
        comments: [
          {
            anchor: 'wrapping the shivering dog in his own jacket',
            note: '动作描写具体，own jacket 呼应前文的雨夜与犹豫，人物弧光自然。',
            kind: 'highlight',
          },
          {
            anchor: 'his voice firmer than he felt',
            note: '表达地道。但此句与“急忙赶回家”之间缺少环境过渡，建议补一句 The rain drummed on his umbrella as they hurried home，增强画面连贯。',
            kind: 'suggestion',
          },
        ],
      },
      {
        text: 'The next morning, Ethan taped a handwritten notice on the school fence. Days passed and nobody called. One evening, his mother stood quietly at the storage room door, watching Ethan feed the little dog. She sighed and smiled, "It seems this place is already its home."',
        comments: [
          {
            anchor: 'watching Ethan feed the little dog',
            note: '母亲态度的转变通过动作与台词呈现，避免了直白说教，是续写的高光处理。',
            kind: 'highlight',
          },
          {
            anchor: 'Days passed and nobody called.',
            note: '情节推进略快。可补一处细节（如小狗日渐亲近 Ethan）让“无人认领”更有情感重量。',
            kind: 'issue',
          },
        ],
      },
    ],
    dimensions: [
      {
        name: '情节与原文融洽度',
        score: 8,
        max: 10,
        comment: '两条续写线均承接材料伏笔（fence、storm、mother 的规则），情节合理。',
      },
      {
        name: '语言丰富度',
        score: 8,
        max: 10,
        comment: '动词准确、句式有变化；可再引入独立主格与非谓语提升档次。',
      },
      {
        name: '衔接与连贯',
        score: 4,
        max: 5,
        comment: '段落间衔接词干净；段内一处场景跳转需要过渡句。',
      },
    ],
    totalScore: 20,
    totalMax: 25,
    grade: '二档上游',
    overall:
      '续写双线完整，对原文伏笔的呼应意识是本文最大亮点。按批注补足 Para 1 的环境过渡与 Para 2 的推进细节后，可冲击 23 分以上。',
  },
}

export const letterTask: WritingTask = {
  title: '应用文 · 建议信',
  introZh: '假定你是李华。你的英国笔友 Jack 来信说他即将参加大考，最近因时间管理混乱而焦虑。请给他回一封建议信。',
  material:
    '内容包括：1. 表示理解与安慰；2. 提出两条时间管理建议；3. 表达祝福。词数 100 左右。\n\nJack 的来信片段：… I have three subjects to revise before the exam, but I always end up scrolling on my phone at midnight. I feel so anxious that I can barely focus in class…',
  framework: [
    {
      label: '开头目的句（表达理解）',
      answer: "I'm sorry to hear that the upcoming exams have been weighing on you. Trust me, almost everyone feels this way at some point.",
    },
    {
      label: '建议一（列清单）',
      answer: 'Making a realistic to-do list each evening helps you start the day with a clear mind.',
    },
    {
      label: '建议二（专注节奏）',
      answer: 'Try the 25-minute focus rule: study with full attention, then take a five-minute break to refresh yourself.',
    },
    {
      label: '结尾祝愿',
      answer: 'I believe you will find your own rhythm soon. Good luck with your exams!',
    },
  ],
  review: {
    title: '学生习作 · 建议信批改',
    prompt: '应用文建议信，满分 25 分。',
    paragraphs: [
      {
        text: "Dear Jack, I'm sorry to hear that the upcoming exams have been weighing on you. Trust me, almost everyone feels this way at some point, so please don't be too hard on yourself.",
        comments: [
          {
            anchor: 'weighing on you',
            note: 'weigh on sb. 用词地道，共情自然，开头即完成“理解与安慰”要点。',
            kind: 'highlight',
          },
        ],
      },
      {
        text: 'Here are two tips that worked for me. First, making a realistic to-do list each evening helps you start the day with a clear mind. Second, try the 25-minute focus rule: study with full attention, then take a five-minute break to refresh yourself.',
        comments: [
          {
            anchor: 'worked for me',
            note: '加入个人经验使建议更可信，好。两条建议之间可加一个 Besides，让层次更清晰。',
            kind: 'suggestion',
          },
        ],
      },
      {
        text: 'I believe you will find your own rhythm soon. Good luck with your exams, and write back to tell me how it goes! Yours, Li Hua',
        comments: [
          {
            anchor: 'Yours, Li Hua',
            note: '书信格式完整，落款正确；结尾回信邀约让交往意图更真实。',
            kind: 'highlight',
          },
        ],
      },
    ],
    dimensions: [
      {
        name: '内容要点',
        score: 9,
        max: 10,
        comment: '三个任务要点齐全，无遗漏、无越界。',
      },
      {
        name: '语言得体',
        score: 8,
        max: 10,
        comment: '句式有变化，语气亲切自然，符合笔友身份。',
      },
      {
        name: '篇章衔接',
        score: 4,
        max: 5,
        comment: '段落功能清晰，第二段内部衔接层次可再上一层。',
      },
    ],
    totalScore: 21,
    totalMax: 25,
    grade: '二档上游',
    overall: '要点齐全、语体得当的规范建议信。若第二条建议前补一个衔接词、并在建议后各补一句理由，说服力会明显提升。',
  },
}
