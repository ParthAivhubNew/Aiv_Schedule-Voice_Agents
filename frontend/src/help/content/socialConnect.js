const p = (text) => ({ type: "paragraph", text });

export const socialConnectDoc = {
  id: "social-connect",
  path: "/help/social/connect",
  title: "Social Accounts & Channels",
  summary: "Connect social media networks via official OAuth, manage publisher permissions, configure test publishing mode, and set up UTM tracking.",
  sections: [
    {
      id: "overview",
      heading: "Overview of Account Connections",
      blocks: [
        p("To publish updates automatically, you must connect your public social channels to Outreach. The Accounts screen manages OAuth credentials, token refresh cycles, and connection status for every supported network."),
        p("Outreach integrates directly with official platform APIs using secure OAuth 2.0 authorization. You never share your social media passwords with Outreach; access can be revoked at any time from your platform settings."),
      ],
    },
    {
      id: "supported-networks",
      heading: "Supported Social Networks & Account Types",
      blocks: [
        p("What you can connect depends on the network:"),
        {
          type: "table",
          headers: ["Network", "Supported Account Types", "Authentication Protocol"],
          rows: [
            ["LinkedIn", "Personal profiles, and company or showcase pages you manage once 'Company page' shows on the LinkedIn card.", "Official LinkedIn OAuth 2.0."],
            ["X (Twitter)", "Brand Accounts and Personal Handles.", "X OAuth 2.0 User Context with tweet.read, tweet.write, and users.read scopes."],
            ["Facebook", "Verified Business Pages.", "Meta Graph API with pages_manage_posts and pages_read_engagement permissions."],
            ["Instagram", "Professional / Business Accounts linked to a Facebook Page.", "Instagram Graph API with instagram_content_publish permissions."],
            ["Threads", "Threads Profiles linked to verified Instagram accounts.", "Meta Threads API."],
            ["Reddit", "User Accounts and Subreddit moderators.", "Reddit OAuth with submit and identity scopes."],
          ],
        },
      ],
    },
    {
      id: "connection-steps",
      heading: "How to Connect a Social Channel",
      blocks: [
        p("Connecting a channel takes less than 30 seconds:"),
        {
          type: "steps",
          items: [
            "Open 'Social accounts' inside Social.",
            "Find the network below your accounts (e.g. LinkedIn) and click 'Connect' or 'Add'.",
            "A secure pop-up window directs you to the network's official sign-in page.",
            "Log in and click 'Authorize Outreach' to grant publishing permissions.",
            "The pop-up closes automatically, and the account appears under 'Your accounts' as 'Ready to post'.",
          ],
        },
        {
          type: "callout",
          tone: "tip",
          title: "More than one account on a network",
          text: "You can connect several accounts on the same network, for example two people's LinkedIn profiles or several Facebook Pages. To add another LinkedIn profile, first sign in to linkedin.com as that person in the same browser, then click 'Add'.",
        },
      ],
    },
    {
      id: "choose-account",
      heading: "Choosing Which Account a Post Goes Out From",
      blocks: [
        p("Each post shows the account it will go out from, next to 'Post as'. When a network has more than one account connected, you can change it:"),
        {
          type: "steps",
          items: [
            "Open the post and pick the account under 'Post as'. If the post was already approved, it needs approving again.",
            "To change where posts go when no account is picked, open 'Social accounts' and click 'Make default' on the account you want.",
            "Posts that were already approved stay on the account they were approved for. Change 'Post as' on a post to move it.",
          ],
        },
        p("A post never goes out from a different account than the one shown. If that account is disconnected, the post is not sent and tells you to reconnect it or pick another."),
      ],
    },
    {
      id: "linkedin-pages",
      heading: "Connecting LinkedIn Company Pages",
      blocks: [
        p("One LinkedIn login can manage many company pages. You choose which of them to post to:"),
        {
          type: "steps",
          items: [
            "Open 'Social accounts' and click 'Company page' on the LinkedIn card. If the card says company pages are coming soon, this is not switched on for your platform.",
            "Sign in to LinkedIn as someone who is a super admin or content admin of the pages.",
            "Tick the pages you want, and pick the one posts go out from.",
            "To send one post from another page, open it and change 'Post as'.",
          ],
        },
      ],
    },
    {
      id: "test-mode",
      heading: "Test Mode: Rehearsing Without Live Publishing",
      blocks: [
        p("If you are setting up Social for the first time and want to verify the entire pipeline without broadcasting to your live followers:"),
        {
          type: "steps",
          items: [
            "Toggle 'Test Mode' to ON at the top of the Accounts screen.",
            "While Test Mode is active, posts move through the full lifecycle: draft, approval, and scheduled execution.",
            "When a post's publishing time arrives, the system simulates publication, validates payload formatting, and logs success—without sending data to live feeds.",
            "Once you are confident in your content templates, toggle Test Mode to OFF to enable real-world broadcasting.",
          ],
        },
      ],
    },
    {
      id: "utm-and-link-tracking",
      heading: "Automated UTM Link Tracking",
      blocks: [
        p("Measuring website traffic generated from social updates is essential for ROI attribution:"),
        {
          type: "steps",
          items: [
            "Enable Link Tracking: Switch on 'Count clicks on links' under Social accounts, 'Links and testing', and press 'Save changes'.",
            "Standard Parameter Injection: Whenever you include a link to your website in a caption, Outreach automatically appends standard Google Analytics parameters: utm_source (e.g. linkedin), utm_medium (social), and utm_campaign (your campaign theme).",
            "Clean Short Links: Links are automatically shortened using your custom domain or Outreach shortener to save character space.",
          ],
        },
      ],
    },
  ],
};
