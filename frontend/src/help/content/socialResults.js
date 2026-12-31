const p = (text) => ({ type: "paragraph", text });

export const socialResultsDoc = {
  id: "social-results",
  path: "/help/social/results",
  title: "Results & Social Listening",
  summary: "Track published content engagement metrics, analyze audience reach, monitor industry mentions, and generate strategic content ideas.",
  sections: [
    {
      id: "overview",
      heading: "Overview of Results & Ideas",
      blocks: [
        p("Publishing content is only the first half of a successful social strategy; understanding how your audience responds is what drives long-term commercial growth. The Results & Ideas section in Social brings together post analytics, mention tracking, and AI-driven ideation."),
        p("The section is divided into three focused sub-screens:"),
        {
          type: "table",
          headers: ["Screen", "Primary Purpose", "Key Metrics Tracked"],
          rows: [
            ["Post Results", "Quantitative performance of published social content across all networks.", "Impressions, engagement rates, reactions, comments, reposts, and link clicks."],
            ["Comments & ideas", "See who commented on your posts, and get ideas for new ones.", "People who commented, and meetings booked from your posts."],
            ["Mentions", "Public posts about you, your competitors or what you sell.", "New posts to reply to or add to your leads."],
          ],
        },
      ],
    },
    {
      id: "post-performance",
      heading: "Analyzing Post Performance Metrics",
      blocks: [
        p("Whenever a post publishes, Outreach begins querying official network APIs to track engagement telemetry over its first 30 days:"),
        {
          type: "steps",
          items: [
            "Impressions & Reach: The total number of times your post appeared in member feeds or search streams.",
            "Engagement Rate: The percentage of viewers who interacted with the post (clicks, likes, comments, or reposts) relative to total impressions.",
            "Click-Through Rate (CTR): The proportion of audience members who clicked through on your embedded website links.",
            "Top Performing Leaderboard: Ranks your historical posts by total engagement, making it easy to identify which formats (e.g. carousel infographics vs text threads) perform best.",
          ],
        },
      ],
    },
    {
      id: "audience-and-ideas",
      heading: "Comments & ideas",
      blocks: [
        p("The page has two tabs:"),
        {
          type: "steps",
          items: [
            "People who commented: open a published post to see who commented or replied, and add them to your leads. People from Facebook and Instagram are shown but can't be added. You can also copy a booking link for the post, or email the post to one of your lead lists.",
            "Ideas for new posts: ideas from your saved companies, your calls, your events and your meetings. Press “Write a draft” and the AI writes it. It waits under “Posts to approve” until you approve it.",
          ],
        },
      ],
    },
    {
      id: "social-listening",
      heading: "Mentions",
      blocks: [
        p("“Mentions” looks for public posts on Reddit, Threads, X and Instagram hashtags. It appears once at least one network can be searched."),
        {
          type: "steps",
          items: [
            "Wants to buy: posts with phrases a buyer might write, such as “recommend an accountant”.",
            "About you: posts that mention your business or products.",
            "About a competitor: posts that mention the names you choose.",
          ],
        },
      ],
    },
    {
      id: "reporting-and-export",
      heading: "Exporting Performance Summaries",
      blocks: [
        p("Share monthly results with marketing executives or clients:"),
        {
          type: "steps",
          items: [
            "Monthly Executive PDF / CSV: Export consolidated performance spreadsheets breaking down monthly audience growth and top-performing posts.",
            "Cross-App Correlation: Compare social engagement spikes against website visits in Leads and inbound call inquiries in Voice.",
          ],
        },
      ],
    },
  ],
};
